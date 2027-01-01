int read_or_default(const int *value)
{
    if (!value)
        return 42;
    return *value;
}
