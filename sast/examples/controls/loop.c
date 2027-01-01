int count_flags(void)
{
    const int flags[] = {1, 0, 1};
    int count = 0;
    for (unsigned i = 0; i < sizeof flags / sizeof flags[0]; ++i)
        count += flags[i];
    return count;
}
