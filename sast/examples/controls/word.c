#include <stdio.h>

int read_word(const char *text)
{
    char word[8];
    return text && sscanf(text, "%7s", word) == 1;
}
