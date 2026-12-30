def misplaced_quotes():
    """Summary.

    >>> print("value")
    value
            """


def spaces_in_blank_lines():
    """Summary.
        
    >>> print("value")
    value
      
    >>> print("value" + chr(32))
    value 
     """


class Raw:
    def misplaced_quotes(self):
        r"""Summary.
            
        >>> print("value" + chr(32))
        value 
            """


# output


def misplaced_quotes():
    """Summary.

    >>> print("value")
    value
    """


def spaces_in_blank_lines():
    """Summary.

    >>> print("value")
    value

    >>> print("value" + chr(32))
    value 
    """


class Raw:
    def misplaced_quotes(self):
        r"""Summary.

        >>> print("value" + chr(32))
        value 
        """
