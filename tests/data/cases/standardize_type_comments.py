def foo(
    a, #type:int
    b, #type: str
    c, # type: List[int]
    d, #  type:  Dict[int, str]
    e, #       type:     ignore
    f, # type : ignore
    g, #  type : ignore
    h, #type:
    i, #   type:
    j, # type:
):
    pass
    
# output
def foo(
    a,  # type: int
    b,  # type: str
    c,  # type: List[int]
    d,  # type: Dict[int, str]
    e,  # type: ignore
    f,  # type : ignore
    g,  #  type : ignore
    h,  # type:
    i,  # type:
    j,  # type:
):
    pass
