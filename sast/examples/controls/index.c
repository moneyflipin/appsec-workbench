int choose_value(unsigned index)
{
    const int data[] = {4, 8, 15, 16};
    if (index >= sizeof data / sizeof data[0])
        return -1;
    return data[index];
}
