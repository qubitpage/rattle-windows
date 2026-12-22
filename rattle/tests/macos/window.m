// Copyright 2026 Qubitpage
// SPDX-License-Identifier: Apache-2.0
//
// Put into the host app for macOS by DYLD_INSERT_LIBRARIES: adds a task in the app's page as a person would, and writes what the window shows to SHOT.
#import <Cocoa/Cocoa.h>
#import <WebKit/WebKit.h>
static WKWebView *web(NSView *v) { if ([v isKindOfClass:WKWebView.class]) return (WKWebView *)v; for (NSView *s in v.subviews) { WKWebView *w = web(s); if (w) return w; } return nil; }
static void save(NSBitmapImageRep *r, NSString *name) { [[r representationUsingType:NSBitmapImageFileTypePNG properties:@{}] writeToFile:[NSString stringWithFormat:@"%s-%@.png", getenv("SHOT"), name] atomically:YES]; }
static void later(double s, dispatch_block_t b) { dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(s * NSEC_PER_SEC)), dispatch_get_main_queue(), b); }
__attribute__((constructor)) static void begin(void) {
    later(6, ^{
        NSWindow *w = NSApp.windows.firstObject; WKWebView *v = web(w.contentView); fprintf(stderr, "window \"%s\" %s, visible %d, page %s\n", w.title.UTF8String, NSStringFromRect(w.frame).UTF8String, w.visible, v.URL.absoluteString.UTF8String ?: "none");
        if (!v) { NSView *c = w.contentView; NSBitmapImageRep *r = [c bitmapImageRepForCachingDisplayInRect:c.bounds]; [c cacheDisplayInRect:c.bounds toBitmapImageRep:r]; save(r, @"console"); later(1, ^{ [NSApp terminate:nil]; }); return; }
        [v evaluateJavaScript:@"var i=document.querySelector('form input[type=text],form input:not([type])');i.value='Rattle runs on a Mac \u2014 \u0219i \u00een rom\u00e2n\u0103';i.form.requestSubmit?i.form.requestSubmit():i.form.submit();document.title" completionHandler:^(id a, NSError *e) { fprintf(stderr, "form: %s %s\n", [a description].UTF8String ?: "", e.description.UTF8String ?: ""); }];
        later(3, ^{ [v takeSnapshotWithConfiguration:nil completionHandler:^(NSImage *i, NSError *e) { if (i) save([[NSBitmapImageRep alloc] initWithData:i.TIFFRepresentation], @"page"); fprintf(stderr, "snapshot %s\n", e.description.UTF8String ?: "ok");
            [v evaluateJavaScript:@"document.body.innerText" completionHandler:^(id a, NSError *e) { fprintf(stderr, "text: %s\n", [a description].UTF8String ?: ""); [NSApp terminate:nil]; }]; }]; });
    });
}
