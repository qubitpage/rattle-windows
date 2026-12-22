/* Copyright 2026 Qubitpage
 * SPDX-License-Identifier: Apache-2.0 */
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

typedef struct { uint64_t count; double mean; int32_t largest; } Summary;

/* A slice of Rattle's is a pointer and a length here. */
void sort_numbers(int32_t *numbers, size_t count, bool (*is_before)(int32_t, int32_t)) {
    for (size_t i = 1; i < count; i++)
        for (size_t j = i; j > 0 && is_before(numbers[j], numbers[j - 1]); j--) {
            int32_t kept = numbers[j]; numbers[j] = numbers[j - 1]; numbers[j - 1] = kept;
        }
}

Summary summarize(const int32_t *numbers, size_t count) {
    Summary it = {count, 0, INT32_MIN};
    for (size_t i = 0; i < count; i++) {
        it.mean += numbers[i];
        if (numbers[i] > it.largest) it.largest = numbers[i];
    }
    if (count) it.mean /= count;
    return it;
}
