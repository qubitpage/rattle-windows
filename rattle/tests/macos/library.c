/* Copyright 2026 Qubitpage
 * SPDX-License-Identifier: Apache-2.0
 *
 * library FILE.dylib: runs a Rattle program that was built as a library, as the host app for iOS does. */
#include <dlfcn.h>
#include <stdio.h>
int main(int count, char **arguments) {
    void *library = dlopen(arguments[1], RTLD_NOW);
    if (!library) { puts(dlerror()); return 1; }
    int (*run)(int, char **) = (int (*)(int, char **))dlsym(library, "rattle_main");
    if (!run) { puts(dlerror()); return 2; }
    int status = run(count, arguments);
    printf("rattle_main gave %d\n", status);
    return status;
}
