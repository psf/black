---

name: Bug report about: Create a report to help us improve Black's quality title: "" labels: "T: bug" assignees: ""

---

<!--
Please make sure that the bug is not already fixed either in newer versions or the
current development version. To confirm this, you have three options:

1. Update Black's version if a newer release exists: `pip install -U black`
2. Install the latest `main` branch directly:
   `pip install "black @ git+https://github.com/psf/black.git"`
3. Or run _Black_ from source on your machine:
   - create a new virtualenv (make sure it's the same Python version);
   - clone this repository;
   - run `pip install -e .[d]`;
   - run `pip install --group tests`
   - make sure it's sane by running `python -m pytest -n auto`; and
   - run `black` like you did last time.
- ->

* *Describe the bug**

<!-- A clear and concise description of what the bug is. -->

- _To Reproduce_*

<!--
Minimal steps to reproduce the behavior with source code and Black's configuration.
- ->

For example, take this code:

```python
this = "code"
```

And run it with these arguments:

```sh
$ black file.py --target-version py315
```

The resulting error is:

> cannot format file.py: INTERNAL ERROR: ...

* *Expected behavior**

<!-- A clear and concise description of what you expected to happen. -->

- _Environment_*

<!-- Please complete the following information: -->

- Black's version: <!-- e.g. [main] -->
- OS and Python version: <!-- e.g. [Linux/Python 3.7.4rc1] -->

* _Additional context_*

<!-- Add any other context about the problem here. -->
