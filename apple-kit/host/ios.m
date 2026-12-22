// Copyright 2026 Qubitpage
// SPDX-License-Identifier: Apache-2.0
//
// The host app for iPhone and iPad. iOS lets no app start a second program, so the Rattle program is a framework in the app,
// and runs in a thread of its own.

#import <UIKit/UIKit.h>
#import <WebKit/WebKit.h>
#import "Console.h"

int rattle_main(int argc, char **argv);

@interface Screen : UIViewController <WKNavigationDelegate, UITextFieldDelegate>
@end

@implementation Screen {
    UITextView *_text;
    UITextField *_input;
    WKWebView *_web;
    NSURL *_page;
    int _toProgram;
    BOOL _hasLine;
}

- (void)viewDidLoad {
    [super viewDidLoad];
    self.view.backgroundColor = UIColor.systemBackgroundColor;
    _text = [UITextView new];
    _text.editable = NO;
    _text.font = [UIFont monospacedSystemFontOfSize:14 weight:UIFontWeightRegular];
    _text.accessibilityIdentifier = @"output";
    _input = [UITextField new];
    _input.placeholder = @"Type a line for the program";
    _input.borderStyle = UITextBorderStyleRoundedRect;
    _input.autocorrectionType = UITextAutocorrectionTypeNo;
    _input.autocapitalizationType = UITextAutocapitalizationTypeNone;
    _input.returnKeyType = UIReturnKeySend;
    _input.delegate = self;
    UIStackView *all = [[UIStackView alloc] initWithArrangedSubviews:@[_text, _input]];
    all.axis = UILayoutConstraintAxisVertical;
    all.spacing = 8;
    all.translatesAutoresizingMaskIntoConstraints = NO;
    [self.view addSubview:all];
    UILayoutGuide *safe = self.view.safeAreaLayoutGuide;
    [NSLayoutConstraint activateConstraints:@[
        [all.topAnchor constraintEqualToAnchor:safe.topAnchor],
        [all.leadingAnchor constraintEqualToAnchor:safe.leadingAnchor constant:12],
        [all.trailingAnchor constraintEqualToAnchor:safe.trailingAnchor constant:-12],
        [all.bottomAnchor constraintLessThanOrEqualToAnchor:safe.bottomAnchor constant:-8],
    ]];
    if (@available(iOS 15, *)) {
        [all.bottomAnchor constraintEqualToAnchor:self.view.keyboardLayoutGuide.topAnchor constant:-8].active = YES;
    } else {
        [all.bottomAnchor constraintEqualToAnchor:safe.bottomAnchor constant:-8].active = YES;
    }
    [self start];
}

- (void)start {
    int input[2], output[2];
    if (pipe(input) || pipe(output)) return [self print:@"No pipe could be made."];
    // What the app itself writes goes there too, so its own log uses os_log only.
    dup2(input[0], 0);
    dup2(output[1], 1);
    dup2(output[1], 2);
    close(input[0]);
    close(output[1]);
    _toProgram = input[1];
    ReadLines(output[0], ^(NSString *line) { [self got:line]; });

    NSString *folder = NSSearchPathForDirectoriesInDomains(NSDocumentDirectory, NSUserDomainMask, YES).firstObject;
    setenv("HOME", folder.fileSystemRepresentation, 1);
    chdir(folder.fileSystemRepresentation);
    [NSThread detachNewThreadWithBlock:^{
        char *arguments[] = {(char *)"program", NULL};
        int code = rattle_main(1, arguments);
        // The last lines are read before this one.
        dispatch_after(dispatch_time(DISPATCH_TIME_NOW, NSEC_PER_SEC / 5), dispatch_get_main_queue(), ^{
            [self->_web removeFromSuperview];
            self->_web = nil;
            [self print:[NSString stringWithFormat:@"\n[The program ended with %d]", code]];
        });
    }];
}

- (void)got:(NSString *)line {
    BOOL isFirst = !_hasLine;
    _hasLine = YES;
    if (isFirst && IsOwnPage(line)) [self show:[NSURL URLWithString:line]];
    else if (!_web) [self print:line];
}

- (void)print:(NSString *)line {
    NSString *all = [_text.text stringByAppendingFormat:@"%@\n", line];
    if (all.length > MostText) all = [all substringFromIndex:all.length - MostText / 2];
    _text.text = all;
    [_text scrollRangeToVisible:NSMakeRange(all.length, 0)];
}

- (void)show:(NSURL *)page {
    _page = page;
    _web = [[WKWebView alloc] initWithFrame:CGRectZero];
    _web.navigationDelegate = self;
    _web.allowsBackForwardNavigationGestures = YES;
    _web.translatesAutoresizingMaskIntoConstraints = NO;
    [_input resignFirstResponder];
    [self.view addSubview:_web];
    [NSLayoutConstraint activateConstraints:@[
        [_web.topAnchor constraintEqualToAnchor:self.view.safeAreaLayoutGuide.topAnchor],
        [_web.leadingAnchor constraintEqualToAnchor:self.view.leadingAnchor],
        [_web.trailingAnchor constraintEqualToAnchor:self.view.trailingAnchor],
        [_web.bottomAnchor constraintEqualToAnchor:self.view.bottomAnchor],
    ]];
    [_web loadRequest:[NSURLRequest requestWithURL:page]];
}

- (void)webView:(WKWebView *)web decidePolicyForNavigationAction:(WKNavigationAction *)action decisionHandler:(void (^)(WKNavigationActionPolicy))decide {
    if (IsSameServer(action.request.URL, _page) || !action.targetFrame.isMainFrame) return decide(WKNavigationActionPolicyAllow);
    decide(WKNavigationActionPolicyCancel);
    [UIApplication.sharedApplication openURL:action.request.URL options:@{} completionHandler:nil];
}

- (BOOL)textFieldShouldReturn:(UITextField *)field {
    NSString *line = [field.text stringByAppendingString:@"\n"];
    [self print:field.text];
    field.text = @"";
    int file = _toProgram;
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{
        NSData *bytes = [line dataUsingEncoding:NSUTF8StringEncoding];
        write(file, bytes.bytes, bytes.length);
    });
    return NO;
}
@end

@interface AppDelegate : UIResponder <UIApplicationDelegate>
@property(nonatomic) UIWindow *window;
@end

@implementation AppDelegate
- (BOOL)application:(UIApplication *)app didFinishLaunchingWithOptions:(NSDictionary *)options {
    self.window = [[UIWindow alloc] initWithFrame:UIScreen.mainScreen.bounds];
    self.window.rootViewController = [Screen new];
    [self.window makeKeyAndVisible];
    return YES;
}
@end

int main(int argc, char **argv) {
    @autoreleasepool { return UIApplicationMain(argc, argv, nil, NSStringFromClass(AppDelegate.class)); }
}
