#include "pcm24.h"

#include <stdio.h>
#include <string.h>

static unsigned checks, failures;

static void check(int ok)
{
    ++checks;
    if (!ok)
        ++failures;
}

int main(void)
{
    static const struct {
        int32_t sample;
        uint8_t bytes[3];
    } pairs[] = {
        {0, {0x00, 0x00, 0x00}},
        {1, {0x01, 0x00, 0x00}},
        {0x123456, {0x56, 0x34, 0x12}},
        {8388607, {0xff, 0xff, 0x7f}},
        {-8388608, {0x00, 0x00, 0x80}},
        {-65536, {0x00, 0x00, 0xff}},
        {-1, {0xff, 0xff, 0xff}}
    };

    for (size_t i = 0; i < sizeof pairs / sizeof pairs[0]; ++i) {
        int32_t value = INT32_MAX;
        uint8_t bytes[3] = {0x55, 0x55, 0x55};
        check(pcm24_decode(pairs[i].bytes, 3, &value) == PCM24_OK);
        check(value == pairs[i].sample);
        check(pcm24_encode(pairs[i].sample, bytes, 3) == PCM24_OK);
        check(memcmp(bytes, pairs[i].bytes, 3) == 0);
        value = INT32_MAX;
        check(pcm24_decode(bytes, 3, &value) == PCM24_OK);
        check(value == pairs[i].sample);
    }
    int32_t previous = 7;
    uint8_t dst[3] = {1, 2, 3};
    check(pcm24_decode(dst, 2, &previous) == PCM24_SHORT);
    check(previous == 7);
    check(pcm24_encode(8388608, dst, 3) == PCM24_RANGE);
    check(dst[0] == 1 && dst[1] == 2 && dst[2] == 3);
    printf("AURA %u %u\n", checks, failures);
    return failures ? 1 : 0;
}
