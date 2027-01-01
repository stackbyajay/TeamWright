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

static void guard_short(uint8_t *buffer, size_t available, size_t allocated)
{
    const uint8_t original[2] = {0xd2, 0x36};
    int32_t previous = INT32_MIN;

    check(pcm24_decode(buffer, available, &previous) == PCM24_SHORT);
    check(previous == INT32_MIN);
    check(pcm24_encode(0x112233, buffer, available) == PCM24_SHORT);
    check(memcmp(original, buffer, allocated) == 0);
    check(pcm24_encode(INT32_MAX, buffer, available) == PCM24_SHORT);
    check(memcmp(original, buffer, allocated) == 0);
    check(pcm24_decode(buffer, available, NULL) == PCM24_NULL);
}

int main(void)
{
    uint8_t one[1] = {0xd2};
    uint8_t two[2] = {0xd2, 0x36};
    guard_short(one, 0, 1);
    guard_short(one, 1, 1);
    guard_short(two, 2, 2);

    int32_t sample = 91;
    check(pcm24_decode(NULL, 0, &sample) == PCM24_NULL);
    check(pcm24_decode(NULL, 3, &sample) == PCM24_NULL);
    check(sample == 91);
    check(pcm24_decode(NULL, 3, NULL) == PCM24_NULL);
    check(pcm24_encode(INT32_MIN, NULL, 0) == PCM24_NULL);
    check(pcm24_encode(0, NULL, 3) == PCM24_NULL);

    const int32_t invalid[] = {INT32_MIN, -8388609, 8388608, INT32_MAX};
    const uint8_t guard[7] = {0x01, 0x55, 0x77, 0xbb, 0x02, 0x03, 0x04};
    uint8_t window[7];
    for (size_t i = 0; i < sizeof invalid / sizeof invalid[0]; ++i) {
        memcpy(window, guard, sizeof window);
        check(pcm24_encode(invalid[i], window + 1, 6) == PCM24_RANGE);
        check(memcmp(window, guard, sizeof window) == 0);
    }

    const uint8_t expected[7] = {0x01, 0x00, 0x00, 0x80, 0x02, 0x03, 0x04};
    memcpy(window, guard, sizeof window);
    check(pcm24_encode(-8388608, window + 1, 6) == PCM24_OK);
    check(memcmp(window, expected, sizeof window) == 0);
    check(pcm24_decode(expected + 1, 6, &sample) == PCM24_OK);
    check(sample == -8388608);
    check(pcm24_decode(expected + 4, 3, &sample) == PCM24_OK);
    check(sample == 0x040302);
    check(pcm24_decode(expected + 4, 3, NULL) == PCM24_NULL);

    /* A partial next sample is legal. Neither adjacent byte may change. */
    for (size_t n = 4; n <= 5; ++n) {
        memcpy(window, guard, sizeof window);
        check(pcm24_encode(-8388608, window + 1, n) == PCM24_OK);
        check(memcmp(window, expected, sizeof window) == 0);
        sample = 17;
        check(pcm24_decode(expected + 1, n, &sample) == PCM24_OK);
        check(sample == -8388608);
    }

    printf("AURA %u %u\n", checks, failures);
    return failures ? 1 : 0;
}
