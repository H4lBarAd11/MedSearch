// Copyright 2026 Riccardo Nevoso. Licensed under the Apache License, Version 2.0.
#import <Foundation/Foundation.h>

/// Starts Python and the engine once; returns "port token", or nil with `error`.
NSString *_Nullable MSStartEngine(NSString *_Nonnull home, NSArray<NSString *> *_Nonnull paths,
                                  NSString *_Nonnull dataDir, NSString *_Nullable *_Nonnull error);

/// Serves again after iOS closed the engine's socket; the same answer.
NSString *_Nullable MSServeAgain(NSString *_Nullable *_Nonnull error);

/// `medsearch` in a terminal: runs cli.py in this process and returns its exit code.
int MSRunCommandLine(NSString *_Nonnull home, NSArray<NSString *> *_Nonnull paths,
                     NSString *_Nonnull dataDir, NSArray<NSString *> *_Nonnull args);
