# flags: --pyx
ctypedef fused number_t:
    int
    double
    float complex
cdef number_t add(number_t a,number_t b):
    return a+b
fused = 1
print(add[double](1.0,2.0))
# output
ctypedef fused number_t:
    int
    double
    float complex


cdef number_t add(number_t a, number_t b):
    return a + b


fused = 1
print(add[double](1.0, 2.0))
