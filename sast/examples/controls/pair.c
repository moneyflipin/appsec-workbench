#include <stdio.h>

int read_pair(const char *text)
{
    char left[4], right[6];
    return text && sscanf(text, "%3s %5s", left, right) == 2;
}
