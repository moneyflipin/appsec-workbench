#include <stdio.h>

void parse(const char *input)
{
    char name[8];
    sscanf(input, "%7s", name);
    puts(name);
}
