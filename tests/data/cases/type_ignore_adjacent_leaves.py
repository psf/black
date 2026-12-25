super(  # type: ignore[misc]
).setUp(  # type: ignore[safe-super]
)

return_value = super(  # type: ignore[misc]
).__new__(  # type: ignore[call-overload]
cls)

super(  # type: ignore[misc]
).__init__(  # type: ignore[call-arg]
**kwargs)

path = globals(  # type: ignore[no-untyped-call]
)[  # type: ignore[index]
"__file__"]

self.assertTrue(first  # type: ignore[has-type]
>  # type: ignore[operator]
second)

index = (index  # type: ignore[has-type]
+  # type: ignore[operator]
1) % count

parts.append(prefix  # type: ignore[arg-type]
if  # type: ignore[truthy-function]
use_prefix else suffix)

total = (first  # type: ignore[has-type]
+  # type: ignore[operator]
second  # type: ignore[has-type]
+ third)

# Other comments after an operator still move to the end of the previous line.
total = (first  # type: ignore[has-type]
+  # comment
second)

# A single type ignore doesn't need to be kept on its own line.
super().setUp(  # type: ignore[safe-super]
)

# output
super(  # type: ignore[misc]
).setUp(  # type: ignore[safe-super]
)

return_value = super(  # type: ignore[misc]
).__new__(  # type: ignore[call-overload]
    cls
)

super(  # type: ignore[misc]
).__init__(  # type: ignore[call-arg]
    **kwargs
)

path = globals(  # type: ignore[no-untyped-call]
)[  # type: ignore[index]
    "__file__"
]

self.assertTrue(
    first  # type: ignore[has-type]
    > second  # type: ignore[operator]
)

index = (
    index  # type: ignore[has-type]
    + 1  # type: ignore[operator]
) % count

parts.append(
    prefix  # type: ignore[arg-type]
    if use_prefix  # type: ignore[truthy-function]
    else suffix
)

total = (
    first  # type: ignore[has-type]
    +  # type: ignore[operator]
    second  # type: ignore[has-type]
    + third
)

# Other comments after an operator still move to the end of the previous line.
total = first + second  # type: ignore[has-type]  # comment

# A single type ignore doesn't need to be kept on its own line.
super().setUp()  # type: ignore[safe-super]
