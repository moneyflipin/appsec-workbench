#include <stdio.h>

void parse(const char *input)
{
    char name[8];
    sscanf(input, "%s", name);
    puts(name);
}
