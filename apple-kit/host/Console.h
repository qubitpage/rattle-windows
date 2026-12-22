// Copyright 2026 Qubitpage
// SPDX-License-Identifier: Apache-2.0
//
// What the hosts of macOS and iOS share: lines of what a Rattle program prints. If its first line is
// http://127.0.0.1:PORT/..., the program serves its own screens, and the host shows them. Otherwise it is a console program.

#import <Foundation/Foundation.h>

static const NSUInteger MostText = 200000;

/// Reads until the other end closes, and gives each line on the main queue.
static void ReadLines(int file, void (^line)(NSString *text)) {
    [NSThread detachNewThreadWithBlock:^{
        NSMutableData *rest = [NSMutableData data];
        char part[4096];
        for (ssize_t n; (n = read(file, part, sizeof part)) > 0 || (n < 0 && errno == EINTR);) {
            if (n < 0) continue;
            [rest appendBytes:part length:(NSUInteger)n];
            for (const char *end; (end = memchr(rest.bytes, '\n', rest.length));) {
                NSUInteger size = (NSUInteger)(end - (const char *)rest.bytes);
                NSString *text = [[NSString alloc] initWithBytes:rest.bytes length:size encoding:NSUTF8StringEncoding] ?: @"(not UTF-8)";
                [rest replaceBytesInRange:NSMakeRange(0, size + 1) withBytes:NULL length:0];
                dispatch_async(dispatch_get_main_queue(), ^{ line(text); });
            }
        }
        if (rest.length) {
            NSString *text = [[NSString alloc] initWithData:rest encoding:NSUTF8StringEncoding] ?: @"(not UTF-8)";
            dispatch_async(dispatch_get_main_queue(), ^{ line(text); });
        }
        close(file);
    }];
}

static BOOL IsOwnPage(NSString *line) { return [line hasPrefix:@"http://127.0.0.1:"]; }

/// Whether a link stays in the app.
static BOOL IsSameServer(NSURL *a, NSURL *b) {
    return [a.scheme isEqual:b.scheme] && [a.host isEqual:b.host] && (a.port == b.port || [a.port isEqual:b.port]);
}
