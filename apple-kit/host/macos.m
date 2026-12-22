// Copyright 2026 Qubitpage
// SPDX-License-Identifier: Apache-2.0
//
// The host app for macOS. It starts the Rattle program, which is beside it in the app, and shows it in a window.

#import <Cocoa/Cocoa.h>
#import <WebKit/WebKit.h>
#import "Console.h"

@interface Host : NSObject <NSApplicationDelegate, WKNavigationDelegate, WKUIDelegate>
@end

@implementation Host {
    NSWindow *_window;
    NSTextView *_text;
    NSTextField *_input;
    WKWebView *_web;
    NSURL *_page;
    NSTask *_program;
    NSPipe *_toProgram;
    BOOL _hasLine;
}

- (void)applicationDidFinishLaunching:(NSNotification *)notification {
    NSString *name = [NSBundle.mainBundle objectForInfoDictionaryKey:@"CFBundleName"];
    [self addMenu:name];
    _window = [[NSWindow alloc] initWithContentRect:NSMakeRect(0, 0, 720, 520)
        styleMask:NSWindowStyleMaskTitled | NSWindowStyleMaskClosable | NSWindowStyleMaskMiniaturizable | NSWindowStyleMaskResizable
        backing:NSBackingStoreBuffered defer:NO];
    _window.title = name;
    _window.releasedWhenClosed = NO;
    [_window center];
    [self showConsole];
    [_window makeKeyAndOrderFront:nil];
    [NSApp activateIgnoringOtherApps:YES];
    [self start];
}

- (void)addMenu:(NSString *)name {
    NSMenu *bar = [NSMenu new], *app = [NSMenu new], *edit = [[NSMenu alloc] initWithTitle:@"Edit"];
    [app addItemWithTitle:[@"Hide " stringByAppendingString:name] action:@selector(hide:) keyEquivalent:@"h"];
    [app addItemWithTitle:[@"Quit " stringByAppendingString:name] action:@selector(terminate:) keyEquivalent:@"q"];
    [edit addItemWithTitle:@"Undo" action:@selector(undo:) keyEquivalent:@"z"];
    [edit addItemWithTitle:@"Redo" action:@selector(redo:) keyEquivalent:@"Z"];
    [edit addItem:NSMenuItem.separatorItem];
    [edit addItemWithTitle:@"Cut" action:@selector(cut:) keyEquivalent:@"x"];
    [edit addItemWithTitle:@"Copy" action:@selector(copy:) keyEquivalent:@"c"];
    [edit addItemWithTitle:@"Paste" action:@selector(paste:) keyEquivalent:@"v"];
    [edit addItemWithTitle:@"Select All" action:@selector(selectAll:) keyEquivalent:@"a"];
    for (NSMenu *menu in @[app, edit]) {
        NSMenuItem *item = [NSMenuItem new];
        item.submenu = menu;
        [bar addItem:item];
    }
    NSApp.mainMenu = bar;
}

- (void)showConsole {
    NSView *all = _window.contentView;
    NSRect box = all.bounds;
    NSScrollView *scroll = [[NSScrollView alloc] initWithFrame:NSMakeRect(0, 44, box.size.width, box.size.height - 44)];
    scroll.autoresizingMask = NSViewWidthSizable | NSViewHeightSizable;
    scroll.hasVerticalScroller = YES;
    _text = [[NSTextView alloc] initWithFrame:scroll.bounds];
    _text.autoresizingMask = NSViewWidthSizable;
    _text.editable = NO;
    _text.font = [NSFont monospacedSystemFontOfSize:13 weight:NSFontWeightRegular];
    _text.textColor = NSColor.textColor;
    _text.textContainerInset = NSMakeSize(8, 8);
    scroll.documentView = _text;
    _input = [[NSTextField alloc] initWithFrame:NSMakeRect(12, 11, box.size.width - 24, 24)];
    _input.autoresizingMask = NSViewWidthSizable;
    _input.placeholderString = @"Type a line for the program";
    _input.target = self;
    _input.action = @selector(send:);
    [all addSubview:scroll];
    [all addSubview:_input];
}

- (void)start {
    NSPipe *output = [NSPipe pipe];
    _toProgram = [NSPipe pipe];
    _program = [NSTask new];
    _program.executableURL = [NSBundle.mainBundle.bundleURL URLByAppendingPathComponent:@"Contents/MacOS/program"];
    _program.currentDirectoryURL = [NSURL fileURLWithPath:NSHomeDirectory()];
    _program.standardInput = _toProgram;
    _program.standardOutput = output;
    _program.standardError = output;
    ReadLines(dup(output.fileHandleForReading.fileDescriptor), ^(NSString *line) { [self got:line]; });
    __weak Host *weak = self;
    _program.terminationHandler = ^(NSTask *task) {
        dispatch_after(dispatch_time(DISPATCH_TIME_NOW, NSEC_PER_SEC / 5), dispatch_get_main_queue(), ^{ [weak ended:task.terminationStatus]; });
    };
    NSError *error = nil;
    if (![_program launchAndReturnError:&error]) [self print:[@"The program didn't start: " stringByAppendingString:error.localizedDescription]];
}

- (void)ended:(int)code {
    [_web removeFromSuperview];
    _web = nil;
    [self print:[NSString stringWithFormat:@"\n[The program ended with %d]", code]];
}

- (void)got:(NSString *)line {
    BOOL isFirst = !_hasLine;
    _hasLine = YES;
    if (isFirst && IsOwnPage(line)) [self show:[NSURL URLWithString:line]];
    else if (!_web) [self print:line];
}

- (void)print:(NSString *)line {
    NSTextStorage *all = _text.textStorage;
    NSDictionary *look = @{NSFontAttributeName: _text.font, NSForegroundColorAttributeName: NSColor.textColor};
    [all appendAttributedString:[[NSAttributedString alloc] initWithString:[line stringByAppendingString:@"\n"] attributes:look]];
    if (all.length > MostText) [all deleteCharactersInRange:NSMakeRange(0, all.length - MostText / 2)];
    [_text scrollRangeToVisible:NSMakeRange(all.length, 0)];
}

- (void)show:(NSURL *)page {
    _page = page;
    _web = [[WKWebView alloc] initWithFrame:_window.contentView.bounds];
    _web.autoresizingMask = NSViewWidthSizable | NSViewHeightSizable;
    _web.navigationDelegate = self;
    [_window.contentView addSubview:_web];
    [_window makeFirstResponder:_web];
    [_web loadRequest:[NSURLRequest requestWithURL:page]];
}

- (void)webView:(WKWebView *)web decidePolicyForNavigationAction:(WKNavigationAction *)action decisionHandler:(void (^)(WKNavigationActionPolicy))decide {
    if (IsSameServer(action.request.URL, _page) || !action.targetFrame.isMainFrame) return decide(WKNavigationActionPolicyAllow);
    decide(WKNavigationActionPolicyCancel);
    [NSWorkspace.sharedWorkspace openURL:action.request.URL];
}

- (void)send:(NSTextField *)field {
    NSString *line = field.stringValue;
    field.stringValue = @"";
    [self print:line];
    int file = _toProgram.fileHandleForWriting.fileDescriptor;
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{
        NSData *bytes = [[line stringByAppendingString:@"\n"] dataUsingEncoding:NSUTF8StringEncoding];
        write(file, bytes.bytes, bytes.length);
    });
}

- (BOOL)applicationShouldTerminateAfterLastWindowClosed:(NSApplication *)app { return YES; }
- (void)applicationWillTerminate:(NSNotification *)notification { _program.terminationHandler = nil; if (_program.running) [_program terminate]; }
@end

int main(void) {
    @autoreleasepool {
        signal(SIGPIPE, SIG_IGN);
        Host *host = [Host new];
        NSApp = [NSApplication sharedApplication];
        NSApp.activationPolicy = NSApplicationActivationPolicyRegular;
        NSApp.delegate = host;
        [NSApp run];
    }
    return 0;
}
