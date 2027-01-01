# Change Log

## Unreleased

<!-- PR authors:
     Please include the PR number in the changelog entry, not the issue number -->

### Highlights

<!-- Include any especially major or disruptive changes here -->

Introduces the 2027 stable style (#5790), stabilizing the following changes:

- Nothing yet

The following changes were not in any previous stable release:

- Bump build dependency `wcwidth` to `0.9.6` with improved string length data, including
  Unicode 18 support (#5737)

### Stable style

<!-- Changes that affect Black's stable style -->

- Don't add trailing whitespace when standardizing a type comment with no value, such as
  `#type:` (#5911)
- Preserve the JSON indentation of Jupyter notebooks when formatting a cell (#6026)
- Skip Jupyter code cells containing a lone surrogate instead of failing to format the
  rest of the notebook (#6045)
- Fix a crash that emptied a Jupyter notebook containing a lone surrogate, such as half
  of an emoji in a cell output (#5918)
- Fix crashes and misformatting when docstrings or comment-only `# fmt: off` /
  `# fmt: on` blocks contain form feeds or other non-newline separators (#5917)
- Fix crash on a docstring line that ends with a form feed, a vertical tab or a Unicode
  line separator (#5840)
- Fix the closing quotes of docstrings containing `>>>` no longer being aligned, and
  trailing whitespace on blank lines in them being kept (#6046)
- Skip Jupyter notebooks whose `kernelspec` declares a non-Python language when the
  optional `language_info` metadata is missing (#5832)
- Fix quote normalization escaping quotes inside f-string and t-string replacement
  fields with nested braces, preceding escaped braces, or multiline expressions (#5793)
- Fix Jupyter notebook cells with CRLF line endings ending in a stray carriage return
  after formatting (#5920)
- Skip Jupyter notebook cells ending in an invalid standalone or double semicolon
  instead of failing to reinstate the semicolon or mutating invalid syntax (#5878)
- Fix unparseable output for an annotated assignment whose target starts with a
  parenthesized target, such as `((obj).attr): int = 5` and `((obj)[0]): int` (#5813)
- Skip Jupyter notebook cells with a non-Python cell magic below a Python one, such as
  `%%bash` below `%%time`, instead of formatting their body as Python (#5930)
- Fix crash when removing redundant parentheses would put multiple `# type: ignore`
  comments on the same line (#5943)
- Fix crash on a starred tuple target in nested parentheses that are split over lines,
  such as `((first,` ... `*rest)) = a` (#5971)
- Fix crash on an awaited expression with several redundant parentheses, such as
  `await (((a).b)())` (#5972)
- Fix a crash when a Jupyter cell contains more than 16 four-character IPython magics
  such as `%pwd` (#5992)
- Fix crash on `await (1).real`, where removing the parentheses produced invalid code
  (#5849)
- Fix crash with `--skip-magic-trailing-comma` on long assignments such as
  `a, b = await (c)`, and don't explode the target if splitting after `await` is enough
  (#6009, #6058, #6062)
- Fix crash on comments inside a bracketed comprehension target, or after a `lambda` in
  a collection, caused by adding a trailing comma in the middle of an element (#5977)
- Fix crash with `--skip-magic-trailing-comma` on a comment before the only item of a
  list or set, when the item is in redundant parentheses and has a trailing comma
  (#5996, #6061)
- Fix crash when consecutive brackets or an operator and its operand are both followed
  by a `# type: ignore` comment (#5951)
- Fix crash on a long comment inside redundant parentheses around an assignment target,
  such as `(a  # comment` followed by `) = call(b)` (#6051)
- Fix crash when removing redundant parentheses would put multiple `# type: ignore`
  comments on the same line before consecutive brackets, such as `f(a)(b)` (#6063)
- Fix crash on a multiline string in a dictionary or slice in a return annotation, such
  as `-> Annotated[Item, Body({}, example={"a": """` ... `"""})]` (#6075)
- Fix crash on a comment inside redundant parentheses that are followed by a type
  comment, such as `x = (f(a)  # comment` followed by `)  # type: int` (#6076)

### Preview style

<!-- Changes that affect Black's preview style -->

- Keep parentheses around single-operator expressions in comprehension `in` clauses
  under `wrap_comprehension_in` instead of exploding an operand (#5856)
- Fix comments being removed from a dict value in redundant parentheses when the key
  contains an operator, such as `a + b:  # comment` followed by `(c),` (#5870)
- Keep hugging parentheses around a collection argument consistently when the collection
  contains a magic trailing comma (#5837)
- Don't wrap long dictionary values in parentheses if it introduces another level of
  splitting (#5817)
- Keep two blank lines before a top-level `# fmt: off` or `# fmt: skip` class after
  imports when comments come right before it (#5885)
- Fix comments being removed from a `case` guard when the next line in the same brackets
  ends with `# fmt: skip` (#5907)
- Fix crash on a comparison operand whose opening parenthesis is followed by a comment
  (#5910)
- Recognize strings starting with `\n` in
  `split_implicit_string_concatenations_at_newlines` and ignore triple-quoted strings
  (#5950)
- Fix crash and extra parentheses on a comparison operand with a comment on its own line
  before the closing parenthesis (#5916)
- Fix crash on a chained assignment whose value is a list in redundant parentheses
  followed by a trailer, when a comment makes the first line too long (#5939)
- Keep trailers on the closing line of brackets with a magic trailing comma when the
  line ends with a comment, such as `)[0]  # comment` (#5976, #5985)
- Keep parentheses around tuples as-written (#5946, #5980)
- Fix an unstable formatting error when splitting a raw string argument in a long call
  when using the unstable `string_processing` feature (#5922)
- Don't unwrap names that could trigger automagics or autocalls in Jupyter notebooks
  (#5961, #6018)
- Don't hug comparators if they already fit on one line (#5839)
- Fix crash and extra spaces inside f-strings in a `case` guard, such as
  `case x if f"{x + 1}" in y:` (#5956)
- Keep commented expressions expanded if the comment is between operands, and move
  trailing operators to after the comment (#5962, #5986)
- Fix crash when splitting a long raw string that contains `\N`, such as
  `r"C:\New folder"`, when using the unstable `string_processing` feature (#5959)
- Keep parentheses around an implicitly concatenated string that is the only element of
  a collection when hugging brackets (#5926)
- Retain spaces within split power operator chains, making the need for the
  `simplify_power_operator_hugging` feature obsolete (#5945)
- Don't explode a dictionary next to an operator, such as in `text % {...}`, if it
  already fits on one line (#5978)
- Fix crash on a starred `for` target in redundant parentheses that contain a comment,
  and remove the space after the `*` in targets such as `for x, *(y, z) in rows:`
  (#6007)
- Fix crash on a dictionary value over several lines whose last line ends with a comma
  and `# fmt: skip` (#5994)
- Fix crash with `--skip-magic-trailing-comma` on a comment before a long generator in
  parentheses that is the only argument of a call and has a trailing comma (#5996)
- Fix crash when an operand and the operator after it both have a `# type: ignore`
  comment and another comment follows on its own line (#6115)

### Configuration

<!-- Changes to how Black can be configured -->

- BREAKING CHANGE: Strictly follow PEP 440 for target version inference from
  `requires-python`, affecting specifiers such as `>3.7`, `~=3.3.0`, and `!=3.3` (#5269)
- Fix stale notebook cache results when switching from a comma-separated cell magic name
  to separate `--python-cell-magics` options (#6020)
- Reject the `src` key in `pyproject.toml`, which could otherwise select files to
  format, including files outside the project (#6021)
- Remove preview features from the `--enable-unstable-feature` help text and JSON
  schema, while still silently allowing them as no-ops on the CLI (#5818)
- Add `--show-files` to print the files Black would format, after applying the inclusion
  and exclusion rules, without formatting them (#5714, #6035)
- Fix `--force-exclude` not excluding a directory passed explicitly on the command line
  when the pattern matches only the directory, like `^/generated/$` (#5833)
- Add `--ignore-fmt-comments` option (#5822, #5938)
- Fix a `PermissionError` crash when formatting files on Windows network drives where
  path resolution is denied (#5886)
- Skip subdirectories that cannot be read during file discovery instead of crashing with
  a `PermissionError` (#5897)
- Ignore an empty `NO_COLOR` environment variable (#5974)
- Fall back to `~/.config/black` when `XDG_CONFIG_HOME` is set to an empty string
  (#5903)
- Fall back to the default cache directory when `BLACK_CACHE_DIR` is set to an empty
  string (#5936)
- Ignore an empty `BLACK_NUM_WORKERS` environment variable and fall back to the default
  worker count (#6011)
- Preserve an LF first line with `--skip-source-first-line` when the rest of the file
  uses CRLF (#6002)
- Honor `--skip-source-first-line` when formatting a string with `--code` (#5914, #5937)
- Fix `--skip-source-first-line` making Jupyter notebooks fail to parse, by ignoring the
  option for notebooks (#5954)
- Show an error that names the file instead of crashing when a `.gitignore` is not UTF-8
  (#5929)
- Read `pyproject.toml` on each `parse_pyproject_toml` call, so that a long-running
  process such as the Vim plugin sees edits (#5935)
- Fix `--check` skipping a Python file after caching it through a symlink with a
  different suffix, such as `.pyi` (#5998)
- Fix later runs, also with `--check`, skipping a file that was edited while Black was
  running, and fix a crash if a file was deleted in the meantime (#6054)
- Skip invalid `.gitignore` files when formatting explicit files or standard input, or
  when using `--exclude` (#5963)
- Format a file only once when it is passed by relative path as well as through a
  directory, as in `black . example.py` (#6016)
- Fix `--skip-source-first-line` and blackd's `X-Skip-Source-First-Line` skipping the
  entire input when lines end in a bare carriage return (#5983)
- Fix Black and `blackd-format` failing to read an encoding declaration in files that
  use bare carriage returns as line endings (#6033)
- Reject non-string values for `include`, `exclude`, `extend-exclude`, and
  `force-exclude` in `pyproject.toml` before converting them to strings (#6029)

### Packaging

<!-- Changes to how Black is packaged, such as dependency requirements -->

### Parser

<!-- Changes to the parser or to version autodetection -->

- Fix parsing of unpacking on the right-hand side of an augmented assignment, such as
  `x += *a, b` (#5844)
- Fix parsing of `match` and `case` lines that use another soft keyword as a name after
  a colon, such as `match (a, {"kind": type(a)}):` (#5957)
- Fix parsing of unpacking in generator expressions and dict comprehensions when the
  unpacked expression uses `or`, `and`, `not`, `if`, comparisons or `lambda`, such as
  `(*a or b for a in c)` and `{**a or b for a in c}` (PEP 798) (#6049)

### Performance

<!-- Changes that improve Black's performance. -->

- Reduce memory use in the AST safety check by sharing repeated labels and indentation
  (#6056)
- Clean up temporary cache file when `Cache.write` fails with `OSError` (#5970)
- Speed up splitting long lines, especially deeply nested collections such as large
  dictionary literals (#5859)
- Make the AST safety check faster: collect its lines in one list (#5892)
- Speed up formatting changed Python files in safe mode by avoiding a redundant
  stability check when formatting has already converged (#5753)
- Speed up parsing files that frequently use `match` and `case` (#6034)
- Speed up formatting files that use `match` or `type` statements by no longer parsing
  them twice with the same grammar when no target version is set (#6116)

### Output

<!-- Changes to Black's terminal output and error messages -->

- Skip notebook cells without a `cell_type` in `--diff`, just as when formatting the
  notebook (#6105)
- Show how to install `black[jupyter]` when `--ipynb` needs a missing dependency while
  formatting a code cell (#6006)
- Report the original line number in parse errors with `--skip-source-first-line`
  (#5895)
- Show only changed code cells in `--diff` when reading a Jupyter notebook from standard
  input, just as when reading a notebook file (#5888)
- Echo the original input when `black -` cannot decode it, so a formatting pipeline does
  not replace the file with empty output (#6103)
- Format stdin alongside files in the same command and echo excluded stdin unchanged
  (#5894)
- Report a configuration error if `project` is not a table when inferring the target
  version from `pyproject.toml` (#5812)
- Quote the right source line in parse errors when an earlier line contains a form feed
  (#5860)
- Report a configuration error if `project.requires-python` is not a string (#5820)
- Don't print `SyntaxWarning`s, such as for invalid escape sequences, when formatting
  Jupyter notebooks (#5915)
- Explain why a JSON file that isn't a version 4 Jupyter notebook, such as a version 3
  notebook, can't be formatted, instead of only reporting `'cells'` (#5982)
- Reject notebook code cells with a JSON object as their source instead of formatting
  only its keys and losing its values (#6068)
- Fix `--diff` output that `patch` and `git apply` reject for files that start with a
  UTF-8 byte order mark, also in `blackd-format` (#5981)
- Fix `--diff --color` showing changed lines starting with `--` or `++` in bold as file
  headers instead of coloring them as deletions or additions (#6028)
- Fix a crash when `black -` reads from a text-only stream such as `io.StringIO` (#6030)
- Allow `--diff --workers 1` to format multiple files when `TMPDIR` is too long for a
  Unix domain socket (#6010)
- Point the caret in parse errors at the unexpected token instead of one character
  before it (#5988)
- Preserve non-ASCII file names in `--diff` headers for files with a different encoding,
  also in `blackd-format` (#5995)
- Fix `--diff` patches for CRLF files without a final newline and files with mixed LF
  and CRLF line endings (#6027)
- Highlight trailing whitespace on added and removed lines with a red background in
  `--diff --color` output, so a removed line ending in a space is visibly different from
  the added line without it (#6066)

### _Blackd_

<!-- Changes to Blackd -->

- BREAKING CHANGE: `BlackDClient` now defaults to `http://localhost:45484`, the default
  port of the `blackd` server itself, instead of `http://localhost:9090` which `blackd`
  only listens on when it is passed `--bind-port 9090` (#5576)
- Fix `blackd` returning HTTP 400 for valid UTF-8 source with a byte order mark (#5999)
- Reject non-positive `blackd-format --line-length` values before sending requests
  (#5900)
- Reject invalid `X-Fast-Or-Safe` header values with HTTP 400 instead of silently
  treating them as `safe` (#5901)
- Prevent `blackd-format` from overwriting input files when the server returns an
  unexpected successful HTTP status (#5908)
- Reject non-positive and non-finite `blackd-format --timeout` values before sending
  requests (#5869)
- Preserve CRLF line endings in `blackd-format --diff` output on Windows (#5814)
- Write the source back to stdout when `blackd-format -` can't format it, as `black -`
  does, instead of writing nothing (#5763)
- Fix `blackd-format --diff` crashing when stdout can't encode the source, by writing
  the diff in the source's encoding like `black --diff` does (#5847)
- Return HTTP 400 for malformed patch versions in the `X-Python-Variant` request header,
  such as `3.6.invalid` (#5851)
- Reject Jupyter notebooks in `blackd-format`, which rewrote them as Python and left
  invalid JSON (#5934)
- Report an invalid `blackd-format --url` value, such as a malformed IPv6 literal, as an
  error instead of crashing with a traceback (#5949)
- Avoid duplicate diffs and concurrent writes in `blackd-format` when a file is passed
  more than once, including by both relative and absolute paths (#5990, #6107)
- Keep `blackd-format` processing other files when an HTTP error response is cut short
  (#6038)

### Integrations

<!-- For example, Docker, GitHub Actions, pre-commit, editors -->

- Fix the GitHub Action's `use_pyproject` option not finding Black when its version is
  in parentheses, as written by Poetry, such as `black (>=26.1.0,<27.0.0)` (#5953)
- Treat a major-only `version` input in the GitHub Action, such as `26`, as `~=26.0`
  instead of `==26`, matching `required-version` in `pyproject.toml` (#5959)
- Vim plugin: use `g:black_target_version` when `:Black` is run without a
  `target_version` argument (#5991)
- Vim plugin: use the target versions from `pyproject.toml` (`target-version` or
  `requires-python`), like the command line does (#6110)

### Documentation

<!-- Major changes to documentation and policies.
     Small docs changes don't need a changelog entry. -->

- Report security vulnerabilities privately through
  [GitHub Security Advisories](https://github.com/psf/black/security/advisories/new)
  instead of Tidelift. (#6032)

## Version 26.12.0

### Highlights

#### Please test the `--preview` style!

Every year in December, the _Black_ team reviews the current code style and considers
many suggested style changes for potential impementation in the next year. We want your
feedback! Please try running `black --preview` on your codebases, and compare the
changes with stable _Black_. Let us know your thoughts -- the good, the bad, and the
ugly -- on Issue #5658.

Later in December, we plan to release a 27.1a1 beta release that stabilize the subset of
preview features we expect to stabilize in the January 27.1.0 release (hopefully most of
them!). Once that comes out, we would appreciate any further feedback! Once a feature is
stabilized, it's often very difficult to undo it, so we try very hard to get it right
the first time.

Also, if this is your first time hearing of the `--preview` option, we welcome feedback
[on the issue tracker](https://github.com/psf/black) or
[in the Discord](https://discord.gg/jN59RZ9gjd) year-round, not just in December!

Thank you so much for your input!

#### Other highlights

- Drop runtime support for Python 3.10 (#5616)
- Build Python 3.15 wheels (#5616)
- Add `blackd-format`, a command-line client for blackd that only uses the standard
  library and formats several files in parallel (#5690, #5778, #5771)

### Stable style

- Fix crash when `# fmt: skip` is on a one-line semicolon-separated block body (#5774,
  #5674, #5588, #5675)
- Fix crash when a comprehension, generator expression or lambda has `# type: ignore`
  comments on more than one of its lines (#5761)
- Fix `--line-ranges` inserting extra blank lines into top-level `async def`,
  `async with`, and `async for` statements whose headers use `# fmt: skip` (#5703)
- Fix `# fmt: skip` inside f-string and t-string replacement fields dropping the
  following newline and producing invalid code (#5728)
- Fix crash for a `...` body under a `def`, `async def` or `class` header that is left
  unformatted by `# fmt: skip` or `--line-ranges` (#5671)
- Remove the extra blank lines at the end of a file when the selected `--line-ranges`
  reaches its last line, matching a full-file run (#5654)
- Fix `# fmt: skip` being ignored when the same comment also contains `# fmt: off` or
  `# yapf: disable`, like `# yapf: disable  # fmt: skip` (#5665)
- Preserve trailing whitespace and tab expansion in multiline docstrings containing
  doctests so formatting no longer breaks their source or expected output (#5687)
- Fix `# fmt: skip` on the last line of a multi-line comprehension producing invalid
  code (#5647)
- Preserve trailing blank lines at EOF in unclosed `# fmt: off` blocks (#5634)
- Fix crash when removing parentheses would combine two `# type: ignore` comments onto
  one line (#5686)
- Fix crash on a walrus wrapped in redundant parentheses as a `with` item, such as
  `with ((a := 1)):` (#5725)
- Fix crash when a tuple used as a `with` item is wrapped in another pair of
  parentheses, such as `with ((a, b)):` or `with (c, (a, b)):` (#5788)
- Fix crash when `# fmt: skip` follows the closing bracket of a multi-line call or
  subscript that isn't the last element of a collection or argument list (#5522)
- Normalize hex codes in unicode escape sequences in f-strings (#5526, #5756)
- Fix `--stdin` output ending in `\r\r\n` instead of `\r\n` when the input uses CRLF
  line endings and does not end with a newline, e.g. a notebook piped to `black -`
  (#5559)
- Fix block headers being dropped or merged into a comment when a comment-only
  `# fmt: off` / `# fmt: on` block comes right before them (#5678, #5549)
- Fix crash when `# fmt: skip` on an opening bracket is followed by more code after the
  closing bracket (#5538, #5586, #5620)
- Fix a parenthesized lambda being turned into a tuple when a standalone comment sits in
  its parameters (#5596, #5533)
- Fix crash when `# fmt: skip` follows the closing parenthesis of a multi-line `from`
  import and another statement on the same line, such as `); import c  # fmt: skip`
  (#5584)
- Fix `--skip-magic-trailing-comma` dropping the trailing comma from a split one-element
  subscript (`a[x,]`) used as a lambda parameter default (#5533)
- Fix crash on bytes literals containing `\u`, `\U` or `\N{...}`, which are not escape
  sequences in bytes and were changed by the escape normalization (#5583)
- Keep comments at the end of a `# fmt: off` region inside brackets unchanged, instead
  of moving a trailing comment to its own line or re-indenting them (#5585)
- Fix unstable formatting when a comment-only `# fmt: off` / `# fmt: on` block comes
  right before an assignment to a tuple, like `a, b = c` (#5679)
- Fix crash when a compound statement header with `# fmt: skip` contains a bracket that
  has its own `# fmt: skip` on the opening line (#5597, #5612, #5610, #5633)
- Fix unstable formatting of a call with an inline comment after an argument when its
  last argument is an implicitly concatenated string (#5587)
- Keep the empty lines before a comment outside the requested `--line-ranges` instead of
  capping them (#5613)
- Fix a `# fmt: skip` comment on a blank line skipping the statement above it (#5615)
- Fix crash on an assignment whose target is split over lines inside redundant
  parentheses and doesn't fit on one line with the value (#5606, #5621, #5662)
- Fix crash when a comment and a `# type: ignore` from the next line are joined onto one
  line and ensure the `# type: ignore` comes first (#5625, #5618)
- Fix crash on consecutive statements that each have `# fmt: skip` on an opening bracket
  (#5626)
- Fix a Jupyter notebook magic in an annotated assignment (for example
  `files: list[str] = !ls`) being replaced with the `get_ipython()` call that IPython
  runs it as (#5628)
- Fix `--line-ranges` failing when an `if`, `for`, `while` or `try` statement has a
  clause with its body on the same line, such as `else: return` (#5635)
- Fix IPython help syntax after an object (`obj?`), wildcard searches (`np.*load*?`) and
  pasted `>>>` prompts being rewritten in Jupyter notebooks. Cells with IPython syntax
  that can't be put back as written are now left unchanged (#5630)
- Fix crash when `# fmt: skip` is on the closing bracket of a `# fmt: off` region that
  ends in a comment (#5643)
- Fix crash on an indented `# fmt: off` in the expression of an f-string field with `=`
  or of a t-string field (#5733, #5653)
- Keep an ignored line holding only a backslash as written instead of crashing or
  dropping it in certain cases (#5681, #5760)
- Fix crash when a `# fmt: off` inside brackets comes right before the trailing comma or
  the rest of the last item (#5651)
- Fix a Jupyter notebook failing to format when one of its cells can't be tokenized, and
  instead just skip the cell (#5652)
- Fix `--line-ranges` producing invalid code when stacked decorators outside the
  selected lines need reindentation (#5672)
- Fix crash on a `# fmt: off` / `# fmt: on` block with only comments in an f-string or
  t-string field (#5701)
- Fix a comment on its own line after a `# fmt: skip` line being moved onto that line
  when it comes right before a closing bracket, which crashed for a `# type: ignore`
  (#5792)
- Fix Jupyter notebook cells crashing or being skipped when combining magics with
  ordinary `get_ipython()` method calls (#5749)
- Don't normalize parens around splittable long string return types, due to a style
  regression in 26.10.0 (#5805)
- Preserve blank lines between imports and unselected statements when using
  `--line-ranges`, and ensure a blank line is added between an unselected import and a
  newly formatted statement (#5493, #5649)
- Keep the parentheses around a walrus that is the only item in a set (for example
  `{(x := f())}`) when targeting Python 3.9 or older (#5502)

### Preview style

#### New preview styles

- Move more compact formatting of nested brackets
  (`hug_parens_with_braces_and_square_brackets`) from `--unstable` to `--preview`
  (#5744)
- Split long standalone boolean expressions containing `and` or `or` across multiple
  lines (#5735)
- Split long async function argument lists before parentheses in type parameter bounds
  (#5779)
- Split long method chains consistently when a standalone comment separates two calls
  (#5518)
- Keep long single-name `from` imports on one line unless they contain comments or a
  magic trailing comma (#5669)
- Keep the optional parentheses around an assignment's right-hand side when removing
  them would produce a first line longer than the line length and the expression
  contains standalone comments (#5638, #5657)
- Remove redundant parentheses around simple top-level expressions (#5516)
- Format long binary operations between collection displays symmetrically when both
  operands fit on their own delimiter-split line (#5259)
- Remove redundant parentheses in subscripts and indexing operators (#5496)
- Remove redundant parentheses around lists and list comprehensions (#5431)
- Remove redundant parentheses around operands in comparison expressions (#5539, #5631)
- Put each string literal of a wrapped implicit string concatenation on its own line
  when the literal ends with a newline (#5554)
- Correctly indent `# fmt: off` comments inside brackets, such as function calls, and
  fix a crash when one comes right before a lone name, number or string (#5643)
- Add parentheses around one-item sequence patterns in `case` statements, such as
  `case x,:` (#5673)
- Keep parentheses around a walrus in a subscript (for example `x[(y := f())]`) when
  targeting Python 3.9 or older (#5619)
- Re-normalize parens around splittable long string return types, restoring regressed
  behavior from 26.10.0 (#5805)

#### Updates to preview styles

- Keep an expression together wherever a standalone comment sits inside the surrounding
  brackets (#5660)
- Retain user-written parens around `in` clauses of comprehensions if they have
  delimiters (#4881, #5726)
- Fix crash when `# fmt: skip` is on the opening bracket of a collection used as a
  binary operand and the expression is split at a short line length (#5609)
- Fix unstable formatting when an unpacking target's redundant parentheses are split
  across lines (#5563)
- Fix unstable formatting of a call whose sole argument is a generator in redundant
  parentheses, e.g. with `--skip-magic-trailing-comma` (#5564)
- Don't add or remove parens around long dict values unless they have delimiters (#5627,
  #5710)
- Remove redundant parentheses around a `yield` of a tuple, such as `(yield a, b)`
  (#5646)
- Fix crash when a dict value is a walrus wrapped in redundant parentheses, such as
  `{1: ((a := 1))}` (#5727)

#### Updates to unstable styles (`string_processing`)

- Keep parentheses around long concatenated strings before comparison operators (#5787)
- Merge adjacent short raw string literals with matching prefixes and quotation marks
  (#5515)
- Avoid adding redundant parentheses around unsplittable strings(#5544)
- Don't remove the parentheses around an implicitly concatenated string in a function
  argument default value when they are needed to keep the line within the line length
  limit (#5558)
- Don't remove the parentheses around an implicitly concatenated string with a trailer
  such as `.format(...)` used as a comparison operand when they are needed to keep the
  line within the line length limit (#5666)
- Split long strings after overloaded binary and augmented assignment operators,
  including middle operands of operator chains (#5562)
- Fix crash on strings in lists, tuples, and sets by not wrapping them in parentheses
  when the wrapped line would still be too long (#5521)
- Don't split a long t-string inside an interpolation, or merge t-strings when that
  would mean escaping a quote in an interpolation (#5764)

### Configuration

- Report a clean configuration error instead of crashing with a traceback when
  auto-discovering a malformed `pyproject.toml` (#5785)
- Reject the `code` key in `pyproject.toml` with a clear error instead of letting it
  hijack the run, and drop it from the JSON schema (#5748)
- Report invalid non-table `tool` values in a selected `pyproject.toml`, and skip them
  when searching for a `[tool.black]` configuration (#5757)
- Stop disregarding leading blank lines, which shifted the lines selected by
  `--line-ranges`, reported the wrong line number in parse errors, and removed form
  feeds on the first line (#5650)
- Reject `--line-ranges` for Jupyter notebooks (#5711)
- Enable the cache when using `--diff` (#5499)
- Respect `--skip-source-first-line` when formatting code passed through stdin (#5580)
- Emit a clear error when running `--diff` in environments where the temporary directory
  path is too long (#5513)
- Treat an unreadable cache file as a cache miss instead of failing the formatting run
  with a "cannot format" error (#5641)
- Reject non-positive `--line-length` values on the command line and in `pyproject.toml`
  instead of silently formatting with them (#5664)

### Parser

- Fix parsing of unpacking in a generator expression passed as the only argument to a
  call, such as `sum(*x for x in y)` (PEP 798) (#5568)
- Fix parsing of starred expressions in subscripts that use `or`, `and`, `not`, `if`,
  comparisons or `lambda`, such as `a[*b or c]` (#5768)
- Fix parsing PEP 810 `lazy` imports after colons, semicolons, and backslash line
  continuations (#5750)

### Performance

- Skip the safety checks for Jupyter notebook cells that are already formatted, making
  `--check` on formatted notebooks about 3x faster (#5683)
- Skip the regular expressions in string quote normalization when a string has no
  backslash and no quote character to escape (#5680)
- Check whether each path is a directory once during file discovery, instead of once for
  every directory level above it (#5724)

### Output

- Emit a warning when an explicitly supplied source directory is the filesystem root
  (#5637)
- Write the content of a file passed through stdin that is excluded with
  `--force-exclude` back unchanged, retaining line endings and non-UTF-8 files (#5530)
- Fix `--check` passing when formatting multiple files is interrupted with Ctrl+C or
  SIGTERM. The run is now reported as aborted and exits with code 1 (#5542)

### _Blackd_

- Preserve non-ASCII source in the Python client when a custom `Content-Type` declares a
  non-UTF-8 charset (#5645)
- Return HTTP 400 for an unknown request charset or input that cannot be decoded using
  the requested charset, instead of HTTP 500 (#5519)
- Keep the first line skipped with `X-Skip-Source-First-Line` inside the patch returned
  for a `X-Diff` request, instead of prepending it as raw text in front of the diff
  (#5573, #5732)
- Fix blackd startup on Windows with more than 61 logical CPUs (#5667)
- Return an empty diff from `BlackDClient.format_code` with `diff=True` when the code is
  already formatted, instead of the unchanged source code (#5730)
- Reject zero and negative `X-Line-Length` values in blackd with HTTP 400 (#5777)

### Integrations

- Fix the GitHub Action picking up `venv.py` from the local repository (#5611)
- Stop including pip & build dependencies in Docker images, nearly halving image size
  (#5707)

### Documentation

- Expand the guide for introducing Black to an existing project with rollout and
  active-branch guidance (#5472)
- Clarify when Black falls back to its user-level configuration (#5786)

## Version 26.10.1

### Highlights

This release fixes a security issue in Black's bundled GitHub Action. Repositories that
use the action are encouraged to update to the latest version of Black immediately. This
update is received automatically when using `psf/black@stable`, and is independent of
the version of Black installed by the action.

When the GitHub Action reads version specifiers from `tool.black.required-version`, it
now only accepts released versions of Black, as it already did for `black` requirements
in dependency lists. Other values, such as URL references, are now rejected. This issue
has been registered as `GHSA-cg8m-r9f2-5wm2`; a CVE identifier is pending.

### Stable style

- Fix a long Jupyter notebook assignment magic (for example `x = !ls -la`) being wrapped
  in parentheses, which IPython can no longer run; such cells are now left unchanged
  (#5481)
- Keep repeated lines outside the selected `--line-ranges` unchanged (#5436)
- Fix `--line-ranges` formatting lines that follow a statement when formatting joins or
  re-indents that statement (#5484)
- Fix `--line-ranges` crashing with an internal error when an unselected statement has a
  `# fmt: skip` comment on the last line before a closing bracket (#5477)
- Prevent moving an encoding declaration (for example `# -*- coding: latin-1 -*-`) onto
  the first two lines of a file (#5487)
- Fix adding an extra trailing blank line inside a multi-line module docstring when its
  last line is near the line length limit (#5494)

### Preview style

- Do not split short expressions on delimiters (such as binary operators, comparisons,
  or comprehensions) inside brackets when preceded by a standalone comment (#5455)
- Fix the unstable `string_processing` feature removing backslash-newline sequences from
  raw strings, which changed their value (#5482)
- Avoid adding unnecessary parentheses around unbreakable right-hand side expressions in
  assignments (such as annotated assignments or subscript targets) (#5473)
- Parenthesize expressions with parameter comments when they exceed the line length
  under `--preview` (#5442)
- Fix `wrap_long_dict_values_in_parens` dropping the parentheses around a right-hand
  side that contains a dictionary, leaving a line over the length limit (#5492)
- Fix the unstable `string_processing` feature adding a space after `*` or `**` in a PEP
  695 type parameter (`* Ts = ...`) when it splits a string in the parameter's default
  (#5504)
- Avoid unnecessary line splits of trailers (such as indexing/subscripts) when an
  earlier bracket split exceeds the line length only due to a trailing comment (#5498)

### Configuration

- Add `--cache-dir` to configure the cache directory from the command line (#5433)
- Don't cache a file as formatted after formatting or checking it with `--line-ranges`,
  which made a later full `black --check` pass and `black` skip the unformatted lines
  (#5476)
- Respect a `.gitignore` that starts with a UTF-8 byte order mark. The mark became part
  of the first pattern, so that pattern never matched and Black formatted files that git
  ignores (#5497)

### Performance

- Avoid quadratic runtime when splitting very long lines with many trailing bracket
  pairs (such as consecutive subscripts) (#5475)

### Integrations

- Fix the GitHub Action crashing on dependency-group includes when `use_pyproject` is
  enabled (#5479)
- When the GitHub Action reads version specifiers from `tool.black.required-version`, it
  now only accepts released versions of Black, as it already did for `black`
  requirements in dependency lists. Other values, such as URL references, are now
  rejected. (#5510)

## Version 26.10.0

### Stable style

- `--line-ranges` no longer inserts an empty line after a docstring when the range
  covers only the docstring itself (#5312)
- Fix `# fmt: skip` on a bracketed ternary turning the surrounding tuple into a call
  (#5464)
- Fix crash when `# fmt: skip` is placed on a one-line function or class with PEP 695
  type parameters (#5429)
- Fix an inline comment after the closing bracket of optional parentheses being moved
  inside the parentheses when the parenthesized expression contains own-line comments
  (#5395)
- Fix unparseable output when `# fmt: skip` is placed on a bracket of an `if`, `while`,
  `for`, or `with` header (#5401, #5405)
- Fix crash when formatting parenthesized expressions with multiple inline comments and
  `# fmt: skip` (#5414)
- Fix parsing Jupyter notebook assignment magics when non-ASCII characters appear
  earlier on the line (#5381)
- Preserve blank lines that come immediately before a `# fmt: on` comment (#5300)
- Keep the parentheses around the target of an annotated assignment (e.g.
  `(x): int = 5`), which prevent CPython from including the name in `__annotations__`
  (#5321)
- Stop treating a t-string in docstring position as a docstring (e.g. `t"  spam  "` as
  the first statement of a module, class or function) (#5287)
- Fix unparseable output for a t-string whose replacement field contains a quote (e.g.
  `t'\'{a["b"]}\''`) (#5265)
- Fix unparseable output for a triple-quoted string whose body ends in an
  already-escaped double quote (e.g. `'''\'''\"'''`) (#5262)
- Fix `--skip-magic-trailing-comma` dropping the trailing comma from a split
  single-element tuple used as a lambda parameter default (#5246)
- Fix unstable formatting when an inline comment sits on optional parentheses (e.g. a
  parenthesized assert message) (#5241)
- Fix `--skip-magic-trailing-comma` dropping the trailing comma of a one-element
  subscript (`a[x,]`) when the line is long enough to be split and contains a power
  operator (#5272)
- Fix crash when a standalone comment sits between tokens of a comprehension or lambda
  (#5144)
- Fix inline comments on a bracket inside a comprehension being dropped (#5330)
- Respect the magic trailing comma in a PEP 695 type parameter list containing a
  `*TypeVarTuple` or `**ParamSpec` (#5244)
- Fix crash when a comment-only `# fmt: off`/`# fmt: on` block is followed by a `with`
  statement after another standalone comment (#5189)
- Fix a crash when splitting `case case if ...` match patterns at very small line
  lengths (#5147)
- Fix multiline docstring indentation when leading tabs are used inside indented
  docstrings (#5148)
- Respect `# fmt: skip` on a line that opens a bracket (e.g.
  `from x import (  # fmt: skip`) when a standalone comment is among the bracket's
  contents (#5161)
- Fix an AST safety error when separate `# type: ignore` comments in a parenthesized
  attribute chain were merged onto one physical line (#5297)
- Preserve comments and blank lines outside requested ranges when formatting with
  `--line-ranges` (#5175)
- Fix crash when `# fmt: skip` is used on one-line `async def`, `async with`, and
  `async for` statements containing a semicolon (#5311)
- Stop converting form feeds or other similar characters in docstrings into newlines
  (#5461)
- Fix `--skip-source-first-line` turning the skipped line's CRLF ending into `\r\r\n`
  when reformatting a file with CRLF line endings (#5438)

### Preview style

#### New preview features

- Add missing blank lines after classes whose last method has an ellipsis body (#5439)
- Split only the brackets holding a magic trailing comma when more trailers follow them
  (e.g. stop splitting inside the `[2]` of `[1,][2](3)`) (#5448)
- Keep dictionary keys containing operators together on one line when the value can be
  wrapped onto a new line instead (#5435)
- Remove redundant parentheses around individual variables in unpacking targets (e.g.
  `for (x), (y) in points:` becomes `for x, y in points:`) (#5416)
- Normalize uppercase `T` prefixes on t-strings to lowercase (#5425)
- Remove redundant parentheses around generator expressions (#5304, #5369)
- Preserve two blank lines before a top-level class starting inside a `# fmt: off` block
  after an import (#5238)
- Fix unnecessary parentheses around short right-hand expressions in indexed assignments
  (e.g. `x[key] = expr`) (#5095)
- Parenthesize tuple expressions in `yield` statements for consistency with function
  calls and returns (#5170)
- Stop splitting between a variable and its operator (`not in`, `==`, `is`, ...) when
  the right-hand side is a bracketed expression, and instead split inside the brackets
  (#5135)
- In `.pyi` stub files, enforce a blank line after a function or method that has a
  docstring-only body when another comment or statement follows it (#5158)

#### Updates to existing preview features

- Fix crash in stub files when `# fmt: skip` is placed on a function in a group of
  same-name decorated functions (e.g. `@overload`s or a property setter) (#5430)
- Keep the parentheses around a lambda used as the iterable of a comprehension (e.g.
  `[x for x in (lambda: 0) if x]`) (#5176, #5200)

#### Updates to existing unstable features

- Do not treat multi-line expressions with merged strings and trailing `# type: ignore`
  comments as single-line unsplittable expressions (#5466)
- Fix duplicated inline comment when stripping the parentheses around a string or
  merging a backslash-continued string on the same line (#5449)
- Split long stringified return annotations even when the function has parameters
  (#5427)
- Don't hug brackets when doing so would join two `# type: ignore` comments onto one
  line (#5271)
- Fix a crash when `# type: ignore` is lost during formatting of a long parenthesized
  string (#5329)
- Fix only the first part of an implicitly concatenated unmergeable string (e.g.
  `r"..." r"..."`) being wrapped in parentheses (#5434)

### Configuration

- Add support for `NO_COLOR` environment variable to disable ANSI output (#5129)
- Remove spurious target version warning when runtime version is included in a
  `--target-version` flag (#5167)
- Fix `--force-exclude` not excluding files whose path contains `..` (e.g.
  `black ../generated/file.py` run from a subdirectory) (#5471)
- Fall back to the default configuration, with a warning, when the given sources share
  no common project root (e.g. they are on different drives on Windows) instead of
  crashing (#5386)
- Fix loading a stale cached `pyproject.toml` path when `--code` is used from different
  working directories in the same process (#5152)
- Add validation for `--line-ranges` values (#5107)
- Ignore empty cache files instead of raising an `EOFError` (#5192)
- Reject non-string `include` and `force-exclude` values in `pyproject.toml` (#5193)
- Validate `BLACK_NUM_WORKERS` values and report invalid values as usage errors instead
  of crashing (#5211)
- Ignore permission errors when reading cache (#5258)

### Packaging

- Reduce the size of Linux standalone binaries by stripping debug symbols during the
  PyInstaller release build (#5223)
- Black is now released using GitHub
  [Immutable Releases](https://docs.github.com/code-security/concepts/supply-chain-security/immutable-releases)
  (#5296)

### Performance

- Fix superlinear runtime growth with the number of input files (#5450)
- Improve performance on strings containing many consecutive backslashes (#5163)
- Improve performance on files with many `# fmt: skip`/`# fmt: off`/`# fmt: on` comments
  (#5169, #5190, #5232)
- Improve performance on long calls and collections (#5177)
- Improve performance on multiline strings inside large collections (e.g. a dict literal
  with triple-quoted strings as values) (#5188)
- Improve performance on files with many soft keywords (e.g. `match`/`case` blocks)
  (#5186)
- Improve performance on long semicolon-separated statements (in the stable style) and
  large dict literals (in `--preview`) (#5184)
- Improve performance of `--line-ranges` on files with many sibling blocks (a long
  `if`/`elif` chain, a `match` with many cases, or many top-level definitions) (#5213)
- Improve performance on deeply nested bracketed expressions (#5171, #5242)
- Improve performance on lists and subscripts holding one long expression without
  operators (e.g. a long run of implicitly concatenated strings inside `[]`) (#5239)
- Improve performance on deeply chained operations (e.g. a long `a ** b ** c ** ...`
  chain) (#5235)
- Improve performance on long `if`/`elif` chains and other compound statements with many
  clauses (#5322)
- Improve performance of `string_processing`:
  - when merging implicitly concatenated f-strings containing long string literals
    (#5165)
  - when merging long implicitly concatenated strings (#5173, #5194)
  - when rewriting large nodes (e.g. `"%s ..." % (a, b, c, ...)`) (#5178, #5199, #5220)
  - when splitting long string literals (#5183)

### Output

- Report parser failures using editor-friendly `path:line:column` locations (#5237)
- Fix crash when writing formatted code or diffs to a `sys.stdout` that has no `buffer`
  attribute (e.g. in Jupyter notebooks) (#5411)
- Report parse failures on Black's own output as internal errors (#5383)

### _Blackd_

- Return HTTP 400 instead of 500 when the `X-Python-Variant` header is empty or has an
  empty entry (e.g. a trailing comma) (#5428)
- Allow optional whitespace around comma-separated versions and `pyi` in the
  `X-Python-Variant` header (#5441)

### Integrations

- Remove unused `migrate-black` script (#5319)
- Support PEP 440 version specifiers in `tool.black.required-version` for the GitHub
  Action (#5399)
- Add outputs (`is_formatted`, `change_count`, `same_count`, `failure_count`) to GitHub
  Action runs (#5408)

### Documentation

- Document `vim-python-pep8-indent`, which provides an `indentexpr` for Black-style
  insert-mode indentation (#5288)

## Version 26.5.1

### Stable style

- Fix unstable formatting of annotated assignments whose subscript annotation contains
  an inline comment (e.g. `x: list[  # pyright: ignore[...]`) (#5130)
- Preserve inline comments (including `# type: ignore`) immediately before a
  `# fmt: skip` line, avoiding AST equivalence failures (#5139)

### Packaging

- Correct the version in the published executables (#5137)

### Documentation

- Add Neovim integration guide covering conform.nvim, ALE, and simple command approaches
  (#5124)

## Version 26.5.0

### Highlights

- Add support for unpacking in comprehensions (PEP 798) and for lazy imports (PEP 810),
  both new syntactic features in Python 3.15 (#5048)
- Python 3.15 is now supported. Compiled wheels are not yet provided for Python 3.15, so
  performance may be slower than on existing Python versions. Wheels will be provided
  once Python 3.15 is later in its release cycle. (#5127)

### Stable style

- Fix `# fmt: skip` being ignored in nested `if` expressions with parenthesized `in`
  clauses (#4903)
- Add syntactic support for Python 3.15 (#5048)
- Fix crash when an f-string follows a `# fmt: off` comment inside brackets (#5097)
- Preserve multiline compound statement headers when `# fmt: skip` is placed on the
  colon line (#5117)

### Preview style

- Improve heuristics around whether blank lines should appear before, within and after
  groups of same-name decorated functions (such as `@overload` groups) in `.pyi` stub
  files (#5021)
- Fix blank lines being removed between a function and a decorated class in `.pyi` stub
  files (#5092)
- Prevent string merger from creating unsplittable long lines when a pragma comment
  (e.g. `# type: ignore`) follows the closing bracket (#5096)

### Packaging

- Run CI on 3.15 (#5127)

### Output

- Improve parse error readability by showing multi-line output with an error pointer.
  (#5068)
- Add `SourceASTParseError` to distinguish source parse failures from internal safety
  errors, improving error reporting when Black's lenient parser accepts input that
  `ast.parse()` rejects (#5080)

### _Blackd_

- Return HTTP 400 (Bad Request) for source parse failures instead of HTTP 500, keeping
  HTTP 500 only for genuine internal safety errors (#5080)

### Integrations

- Added documentation for doctest formatting tools and updated the integrations index to
  match (#4916)

### Documentation

- Use "Version X.Y.Z" headings in changelog for stable permalink anchors on ReadTheDocs
  (#5063)
- Note in the editor integrations that the SublimeText `sublack` plugin is archived and
  unmaintained (#5082)

## Version 26.3.1

### Stable style

- Prevent Jupyter notebook magic masking collisions from corrupting cells by using
  exact-length placeholders for short magics and aborting if a placeholder can no longer
  be unmasked safely (#5038)

### Configuration

- Always hash cache filename components derived from `--python-cell-magics` so custom
  magic names cannot affect cache paths (#5038)

### _Blackd_

- Disable browser-originated requests by default, add configurable origin allowlisting
  and request body limits, and bound executor submissions to improve backpressure
  (#5039)

## Version 26.3.0

### Stable style

- Don't double-decode input, causing non-UTF-8 files to be corrupted (#4964)
- Fix crash on standalone comment in lambda default arguments (#4993)
- Preserve parentheses when `# type: ignore` comments would be merged with other
  comments on the same line, preventing AST equivalence failures (#4888)

### Preview style

- Fix bug where `if` guards in `case` blocks were incorrectly split when the pattern had
  a trailing comma (#4884)
- Fix `string_processing` crashing on unassigned long string literals with trailing
  commas (one-item tuples) (#4929)
- Simplify implementation of the power operator "hugging" logic (#4918)

### Packaging

- Fix shutdown errors in PyInstaller builds on macOS by disabling multiprocessing in
  frozen environments (#4930)

### Performance

- Introduce winloop for windows as an alternative to uvloop (#4996)
- Remove deprecated function `uvloop.install()` in favor of `uvloop.new_event_loop()`
  (#4996)
- Rename `maybe_install_uvloop` function to `maybe_use_uvloop` to simplify loop
  installation and creation of either a uvloop/winloop eventloop or default eventloop
  (#4996)

### Output

- Emit a clear warning when the target Python version is newer than the running Python
  version, since AST safety checks cannot parse newer syntax. Also replace the
  misleading "INTERNAL ERROR" message with an actionable error explaining the version
  mismatch (#4983)

### _Blackd_

- Introduce winloop to be used when windows in use which enables blackd to run faster on
  windows when winloop is installed. (#4996)

### Integrations

- Remove unused gallery script (#5030)
- Harden parsing of `black` requirements in the GitHub Action when `use_pyproject` is
  enabled so that only version specifiers are accepted and direct references such as
  `black @ https://...` are rejected. Users should upgrade to the latest version of the
  action as soon as possible. This update is received automatically when using
  `psf/black@stable`, and is independent of the version of Black installed by the
  action. (#5031)

### Documentation

- Expand preview style documentation with detailed examples for `wrap_comprehension_in`,
  `simplify_power_operator_hugging`, and `wrap_long_dict_values_in_parens` features
  (#4987)
- Add detailed documentation for formatting Jupyter Notebooks (#5009)

## Version 26.1.0

### Highlights

Introduces the 2026 stable style (#4892), stabilizing the following changes:

- `always_one_newline_after_import`: Always force one blank line after import
  statements, except when the line after the import is a comment or an import statement
  (#4489)
- `fix_fmt_skip_in_one_liners`: Fix `# fmt: skip` behavior on one-liner declarations,
  such as `def foo(): return "mock" # fmt: skip`, where previously the declaration would
  have been incorrectly collapsed (#4800)
- `fix_module_docstring_detection`: Fix module docstrings being treated as normal
  strings if preceded by comments (#4764)
- `fix_type_expansion_split`: Fix type expansions split in generic functions (#4777)
- `multiline_string_handling`: Make expressions involving multiline strings more compact
  (#1879)
- `normalize_cr_newlines`: Add `\r` style newlines to the potential newlines to
  normalize file newlines both from and to (#4710)
- `remove_parens_around_except_types`: Remove parentheses around multiple exception
  types in `except` and `except*` without `as` (#4720)
- `remove_parens_from_assignment_lhs`: Remove unnecessary parentheses from the left-hand
  side of assignments while preserving magic trailing commas and intentional multiline
  formatting (#4865)
- `standardize_type_comments`: Format type comments which have zero or more spaces
  between `#` and `type:` or between `type:` and value to `# type: (value)` (#4645)

The following change was not in any previous stable release:

- Regenerated the `_width_table.py` and added tests for the Khmer language (#4253)

This release also bumps `pathspec` to v1 and fixes inconsistencies with Git's
`.gitignore` logic (#4958). Now, files will be ignored if a pattern matches them, even
if the parent directory is directly unignored. For example, Black would previously
format `exclude/not_this/foo.py` with this `.gitignore`:

```
exclude/
!exclude/not_this/
```

Now, `exclude/not_this/foo.py` will remain ignored. To ensure `exclude/not_this/` and
all of its children are included in formatting (and in Git), use this `.gitignore`:

```
*/exclude/*
!*/exclude/not_this/
```

This new behavior matches Git. The leading `*/` are only necessary if you wish to ignore
matching subdirectories (like the previous behavior did), and not just matching root
directories.

### Output

- Explicitly shutdown the multiprocessing manager when run in diff mode too (#4952)

### Integrations

- Upgraded PyPI upload workflow to use Trusted Publishing (#4611)

## Version 25.12.0

### Highlights

- Black no longer supports running with Python 3.9 (#4842)

### Stable style

- Fix bug where comments preceding `# fmt: off`/`# fmt: on` blocks were incorrectly
  removed, particularly affecting Jupytext's `# %% [markdown]` comments (#4845)
- Fix crash when multiple `# fmt: skip` comments are used in a multi-part if-clause, on
  string literals, or on dictionary entries with long lines (#4872)
- Fix possible crash when `fmt: ` directives aren't on the top level (#4856)

### Preview style

- Fix `fmt: skip` skipping the line after instead of the line it's on (#4855)
- Remove unnecessary parentheses from the left-hand side of assignments while preserving
  magic trailing commas and intentional multiline formatting (#4865)
- Fix `fix_fmt_skip_in_one_liners` crashing on `with` statements (#4853)
- Fix `fix_fmt_skip_in_one_liners` crashing on annotated parameters (#4854)
- Fix new lines being added after imports with `# fmt: skip` on them (#4894)

### Packaging

- Releases now include arm64 Windows binaries and wheels (#4814)

### Integrations

- Add `output-file` input to GitHub Action `psf/black` to write formatter output to a
  file for artifact capture and log cleanliness (#4824)

## Version 25.11.0

### Highlights

- Enable base 3.14 support (#4804)
- Add support for the new Python 3.14 t-string syntax introduced by PEP 750 (#4805)

### Stable style

- Fix bug where comments between `# fmt: off` and `# fmt: on` were reformatted (#4811)
- Comments containing fmt directives now preserve their exact formatting instead of
  being normalized (#4811)

### Preview style

- Move `multiline_string_handling` from `--unstable` to `--preview` (#4760)
- Fix bug where module docstrings would be treated as normal strings if preceded by
  comments (#4764)
- Fix bug where python 3.12 generics syntax split line happens weirdly (#4777)
- Standardize type comments to form `# type: <value>` (#4645)
- Fix `fix_fmt_skip_in_one_liners` preview feature to respect `# fmt: skip` for compound
  statements with semicolon-separated bodies (#4800)

### Configuration

- Add `no_cache` option to control caching behavior. (#4803)

### Packaging

- Releases now include arm64 Linux binaries (#4773)

### Output

- Write unchanged content to stdout when excluding formatting from stdin using pipes
  (#4610)

### _Blackd_

- Implemented BlackDClient. This simple python client allows to easily send formatting
  requests to blackd (#4774)

### Integrations

- Enable 3.14 base CI (#4804)
- Enhance GitHub Action `psf/black` to support the `required-version` major-version-only
  "stability" format when using pyproject.toml (#4770)
- Improve error message for vim plugin users. It now handles independently vim version
- Vim: Warn on unsupported Vim and Python versions independently (#4772)
- Vim: Print the import paths when importing black fails (#4675)
- Vim: Fix handling of virtualenvs that have a different Python version (#4675)

## Version 25.9.0

### Highlights

- Remove support for pre-python 3.7 `await/async` as soft keywords/variable names
  (#4676)

### Stable style

- Fix crash while formatting a long `del` statement containing tuples (#4628)
- Fix crash while formatting expressions using the walrus operator in complex `with`
  statements (#4630)
- Handle `# fmt: skip` followed by a comment at the end of file (#4635)
- Fix crash when a tuple appears in the `as` clause of a `with` statement (#4634)
- Fix crash when tuple is used as a context manager inside a `with` statement (#4646)
- Fix crash when formatting a `\` followed by a `\r` followed by a comment (#4663)
- Fix crash on a `\\r\n` (#4673)
- Fix crash on `await ...` (where `...` is a literal `Ellipsis`) (#4676)
- Fix crash on parenthesized expression inside a type parameter bound (#4684)
- Fix crash when using line ranges excluding indented single line decorated items
  (#4670)

### Preview style

- Fix a bug where one-liner functions/conditionals marked with `# fmt: skip` would still
  be formatted (#4552)
- Improve `multiline_string_handling` with ternaries and dictionaries (#4657)
- Fix a bug where `string_processing` would not split f-strings directly after
  expressions (#4680)
- Wrap the `in` clause of comprehensions across lines if necessary (#4699)
- Remove parentheses around multiple exception types in `except` and `except*` without
  `as`. (#4720)
- Add `\r` style newlines to the potential newlines to normalize file newlines both from
  and to (#4710)

### Parser

- Rewrite tokenizer to improve performance and compliance (#4536)
- Fix bug where certain unusual expressions (e.g., lambdas) were not accepted in type
  parameter bounds and defaults. (#4602)

### Performance

- Avoid using an extra process when running with only one worker (#4734)

### Integrations

- Fix the version check in the vim file to reject Python 3.8 (#4567)
- Enhance GitHub Action `psf/black` to read Black version from an additional section in
  pyproject.toml: `[project.dependency-groups]` (#4606)
- Build gallery docker image with python3-slim and reduce image size (#4686)

### Documentation

- Add FAQ entry for windows emoji not displaying (#4714)

## Version 25.1.0

### Highlights

This release introduces the new 2025 stable style (#4558), stabilizing the following
changes:

- Normalize casing of Unicode escape characters in strings to lowercase (#2916)
- Fix inconsistencies in whether certain strings are detected as docstrings (#4095)
- Consistently add trailing commas to typed function parameters (#4164)
- Remove redundant parentheses in if guards for case blocks (#4214)
- Add parentheses to if clauses in case blocks when the line is too long (#4269)
- Whitespace before `# fmt: skip` comments is no longer normalized (#4146)
- Fix line length computation for certain expressions that involve the power operator
  (#4154)
- Check if there is a newline before the terminating quotes of a docstring (#4185)
- Fix type annotation spacing between `*` and more complex type variable tuple (#4440)

The following changes were not in any previous release:

- Remove parentheses around sole list items (#4312)
- Generic function definitions are now formatted more elegantly: parameters are split
  over multiple lines first instead of type parameter definitions (#4553)

### Stable style

- Fix formatting cells in IPython notebooks with magic methods and starting or trailing
  empty lines (#4484)
- Fix crash when formatting `with` statements containing tuple generators/unpacking
  (#4538)

### Preview style

- Fix/remove string merging changing f-string quotes on f-strings with internal quotes
  (#4498)
- Collapse multiple empty lines after an import into one (#4489)
- Prevent `string_processing` and `wrap_long_dict_values_in_parens` from removing
  parentheses around long dictionary values (#4377)
- Move `wrap_long_dict_values_in_parens` from the unstable to preview style (#4561)

### Packaging

- Store license identifier inside the `License-Expression` metadata field, see
  [PEP 639](https://peps.python.org/pep-0639/). (#4479)

### Performance

- Speed up the `is_fstring_start` function in Black's tokenizer (#4541)

### Integrations

- If using stdin with `--stdin-filename` set to a force excluded path, stdin won't be
  formatted. (#4539)

## Version 24.10.0

### Highlights

- Black is now officially tested with Python 3.13 and provides Python 3.13
  mypyc-compiled wheels. (#4436) (#4449)
- Black will issue an error when used with Python 3.12.5, due to an upstream memory
  safety issue in Python 3.12.5 that can cause Black's AST safety checks to fail. Please
  use Python 3.12.6 or Python 3.12.4 instead. (#4447)
- Black no longer supports running with Python 3.8 (#4452)

### Stable style

- Fix crashes involving comments in parenthesised return types or `X | Y` style unions.
  (#4453)
- Fix skipping Jupyter cells with unknown `%%` magic (#4462)

### Preview style

- Fix type annotation spacing between * and more complex type variable tuple (i.e.
  `def fn(*args: *tuple[*Ts, T]) -> None: pass`) (#4440)

### Caching

- Fix bug where the cache was shared between runs with and without `--unstable` (#4466)

### Packaging

- Upgrade version of mypyc used to 1.12 beta (#4450) (#4449)
- `blackd` now requires a newer version of aiohttp. (#4451)

### Output

- Added Python target version information on parse error (#4378)
- Add information about Black version to internal error messages (#4457)

## Version 24.8.0

### Stable style

- Fix crash when `# fmt: off` is used before a closing parenthesis or bracket. (#4363)

### Packaging

- Packaging metadata updated: docs are explicitly linked, the issue tracker is now also
  linked. This improves the PyPI listing for Black. (#4345)

### Parser

- Fix regression where Black failed to parse a multiline f-string containing another
  multiline string (#4339)
- Fix regression where Black failed to parse an escaped single quote inside an f-string
  (#4401)
- Fix bug with Black incorrectly parsing empty lines with a backslash (#4343)
- Fix bugs with Black's tokenizer not handling `\{` inside f-strings very well (#4422)
- Fix incorrect line numbers in the tokenizer for certain tokens within f-strings
  (#4423)

### Performance

- Improve performance when a large directory is listed in `.gitignore` (#4415)

### _Blackd_

- Fix blackd (and all extras installs) for docker container (#4357)

## Version 24.4.2

This is a bugfix release to fix two regressions in the new f-string parser introduced in
24.4.1.

### Parser

- Fix regression where certain complex f-strings failed to parse (#4332)

### Performance

- Fix bad performance on certain complex string literals (#4331)

## Version 24.4.1

### Highlights

- Add support for the new Python 3.12 f-string syntax introduced by PEP 701 (#3822)

### Stable style

- Fix crash involving indented dummy functions containing newlines (#4318)

### Parser

- Add support for type parameter defaults, a new syntactic feature added to Python 3.13
  by PEP 696 (#4327)

### Integrations

- Github Action now works even when `git archive` is skipped (#4313)

## Version 24.4.0

### Stable style

- Fix unwanted crashes caused by AST equivalency check (#4290)

### Preview style

- `if` guards in `case` blocks are now wrapped in parentheses when the line is too long.
  (#4269)
- Stop moving multiline strings to a new line unless inside brackets (#4289)

### Integrations

- Add a new option `use_pyproject` to the GitHub Action `psf/black`. This will read the
  Black version from `pyproject.toml`. (#4294)

## Version 24.3.0

### Highlights

This release is a milestone: it fixes Black's first CVE security vulnerability. If you
run Black on untrusted input, or if you habitually put thousands of leading tab
characters in your docstrings, you are strongly encouraged to upgrade immediately to fix
[CVE-2024-21503](https://cve.mitre.org/cgi-bin/cvename.cgi?name=CVE-2024-21503).

This release also fixes a bug in Black's AST safety check that allowed Black to make
incorrect changes to certain f-strings that are valid in Python 3.12 and higher.

### Stable style

- Don't move comments along with delimiters, which could cause crashes (#4248)
- Strengthen AST safety check to catch more unsafe changes to strings. Previous versions
  of Black would incorrectly format the contents of certain unusual f-strings containing
  nested strings with the same quote type. Now, Black will crash on such strings until
  support for the new f-string syntax is implemented. (#4270)
- Fix a bug where line-ranges exceeding the last code line would not work as expected
  (#4273)

### Performance

- Fix catastrophic performance on docstrings that contain large numbers of leading tab
  characters. This fixes
  [CVE-2024-21503](https://cve.mitre.org/cgi-bin/cvename.cgi?name=CVE-2024-21503).
  (#4278)

### Documentation

- Note what happens when `--check` is used with `--quiet` (#4236)

## Version 24.2.0

### Stable style

- Fixed a bug where comments where mistakenly removed along with redundant parentheses
  (#4218)

### Preview style

- Move the `hug_parens_with_braces_and_square_brackets` feature to the unstable style
  due to an outstanding crash and proposed formatting tweaks (#4198)
- Fixed a bug where base expressions caused inconsistent formatting of \*\* in ternary
  expression (#4154)
- Checking for newline before adding one on docstring that is almost at the line limit
  (#4185)
- Remove redundant parentheses in `case` statement `if` guards (#4214).

### Configuration

- Fix issue where _Black_ would ignore input files in the presence of symlinks (#4222)
- _Black_ now ignores `pyproject.toml` that is missing a `tool.black` section when
  discovering project root and configuration. Since _Black_ continues to use version
  control as an indicator of project root, this is expected to primarily change behavior
  for users in a monorepo setup (desirably). If you wish to preserve previous behavior,
  simply add an empty `[tool.black]` to the previously discovered `pyproject.toml`
  (#4204)

### Output

- Black will swallow any `SyntaxWarning`s or `DeprecationWarning`s produced by the `ast`
  module when performing equivalence checks (#4189)

### Integrations

- Add a JSONSchema and provide a validate-pyproject entry-point (#4181)

## Version 24.1.1

Bugfix release to fix a bug that made Black unusable on certain file systems with strict
limits on path length.

### Preview style

- Consistently add trailing comma on typed parameters (#4164)

### Configuration

- Shorten the length of the name of the cache file to fix crashes on file systems that
  do not support long paths (#4176)

## Version 24.1.0

### Highlights

This release introduces the new 2024 stable style (#4106), stabilizing the following
changes:

- Add parentheses around `if`-`else` expressions (#2278)
- Dummy class and function implementations consisting only of `...` are formatted more
  compactly (#3796)
- If an assignment statement is too long, we now prefer splitting on the right-hand side
  (#3368)
- Hex codes in Unicode escape sequences are now standardized to lowercase (#2916)
- Allow empty first lines at the beginning of most blocks (#3967, #4061)
- Add parentheses around long type annotations (#3899)
- Enforce newline after module docstrings (#3932, #4028)
- Fix incorrect magic trailing comma handling in return types (#3916)
- Remove blank lines before class docstrings (#3692)
- Wrap multiple context managers in parentheses if combined in a single `with` statement
  (#3489)
- Fix bug in line length calculations for power operations (#3942)
- Add trailing commas to collection literals even if there's a comment after the last
  entry (#3393)
- When using `--skip-magic-trailing-comma` or `-C`, trailing commas are stripped from
  subscript expressions with more than 1 element (#3209)
- Add extra blank lines in stubs in a few cases (#3564, #3862)
- Accept raw strings as docstrings (#3947)
- Split long lines in case blocks (#4024)
- Stop removing spaces from walrus operators within subscripts (#3823)
- Fix incorrect formatting of certain async statements (#3609)
- Allow combining `# fmt: skip` with other comments (#3959)

There are already a few improvements in the `--preview` style, which are slated for the
2025 stable style. Try them out and
[share your feedback](https://github.com/psf/black/issues). In the past, the preview
style has included some features that we were not able to stabilize. This year, we're
adding a separate `--unstable` style for features with known problems. Now, the
`--preview` style only includes features that we actually expect to make it into next
year's stable style.

### Stable style

Several bug fixes were made in features that are moved to the stable style in this
release:

- Fix comment handling when parenthesising conditional expressions (#4134)
- Fix bug where spaces were not added around parenthesized walruses in subscripts,
  unlike other binary operators (#4109)
- Remove empty lines before docstrings in async functions (#4132)
- Address a missing case in the change to allow empty lines at the beginning of all
  blocks, except immediately before a docstring (#4130)
- For stubs, fix logic to enforce empty line after nested classes with bodies (#4141)

### Preview style

- Add `--unstable` style, covering preview features that have known problems that would
  block them from going into the stable style. Also add the `--enable-unstable-feature`
  flag; for example, use
  `--enable-unstable-feature hug_parens_with_braces_and_square_brackets` to apply this
  preview feature throughout 2024, even if a later Black release downgrades the feature
  to unstable (#4096)
- Format module docstrings the same as class and function docstrings (#4095)
- Fix crash when using a walrus in a dictionary (#4155)
- Fix unnecessary parentheses when wrapping long dicts (#4135)
- Stop normalizing spaces before `# fmt: skip` comments (#4146)

### Configuration

- Print warning when configuration in `pyproject.toml` contains an invalid key (#4165)
- Fix symlink handling, properly ignoring symlinks that point outside of root (#4161)
- Fix cache mtime logic that resulted in false positive cache hits (#4128)
- Remove the long-deprecated `--experimental-string-processing` flag. This feature can
  currently be enabled with `--preview --enable-unstable-feature string_processing`.
  (#4096)

### Integrations

- Revert the change to run Black's pre-commit integration only on specific git hooks
  (#3940) for better compatibility with older versions of pre-commit (#4137)

## Version 23.12.1

### Packaging

- Fixed a bug that included dependencies from the `d` extra by default (#4108)

## Version 23.12.0

### Highlights

It's almost 2024, which means it's time for a new edition of _Black_'s stable style!
Together with this release, we'll put out an alpha release 24.1a1 showcasing the draft
2024 stable style, which we'll finalize in the January release. Please try it out and
[share your feedback](https://github.com/psf/black/issues/4042).

This release (23.12.0) will still produce the 2023 style. Most but not all of the
changes in `--preview` mode will be in the 2024 stable style.

### Stable style

- Fix bug where `# fmt: off` automatically dedents when used with the `--line-ranges`
  option, even when it is not within the specified line range. (#4084)
- Fix feature detection for parenthesized context managers (#4104)

### Preview style

- Prefer more equal signs before a break when splitting chained assignments (#4010)
- Standalone form feed characters at the module level are no longer removed (#4021)
- Additional cases of immediately nested tuples, lists, and dictionaries are now
  indented less (#4012)
- Allow empty lines at the beginning of all blocks, except immediately before a
  docstring (#4060)
- Fix crash in preview mode when using a short `--line-length` (#4086)
- Keep suites consisting of only an ellipsis on their own lines if they are not
  functions or class definitions (#4066) (#4103)

### Configuration

- `--line-ranges` now skips _Black_'s internal stability check in `--safe` mode. This
  avoids a crash on rare inputs that have many unformatted same-content lines. (#4034)

### Packaging

- Upgrade to mypy 1.7.1 (#4049) (#4069)
- Faster compiled wheels are now available for CPython 3.12 (#4070)

### Integrations

- Enable 3.12 CI (#4035)
- Build docker images in parallel (#4054)
- Build docker images with 3.12 (#4055)

## Version 23.11.0

### Highlights

- Support formatting ranges of lines with the new `--line-ranges` command-line option
  (#4020)

### Stable style

- Fix crash on formatting bytes strings that look like docstrings (#4003)
- Fix crash when whitespace followed a backslash before newline in a docstring (#4008)
- Fix standalone comments inside complex blocks crashing Black (#4016)
- Fix crash on formatting code like `await (a ** b)` (#3994)
- No longer treat leading f-strings as docstrings. This matches Python's behaviour and
  fixes a crash (#4019)

### Preview style

- Multiline dicts and lists that are the sole argument to a function are now indented
  less (#3964)
- Multiline unpacked dicts and lists as the sole argument to a function are now also
  indented less (#3992)
- In f-string debug expressions, quote types that are visible in the final string are
  now preserved (#4005)
- Fix a bug where long `case` blocks were not split into multiple lines. Also enable
  general trailing comma rules on `case` blocks (#4024)
- Keep requiring two empty lines between module-level docstring and first function or
  class definition (#4028)
- Add support for single-line format skip with other comments on the same line (#3959)

### Configuration

- Consistently apply force exclusion logic before resolving symlinks (#4015)
- Fix a bug in the matching of absolute path names in `--include` (#3976)

### Performance

- Fix mypyc builds on arm64 on macOS (#4017)

### Integrations

- Black's pre-commit integration will now run only on git hooks appropriate for a code
  formatter (#3940)

## Version 23.10.1

### Highlights

- Maintenance release to get a fix out for GitHub Action edge case (#3957)

### Preview style

- Fix merging implicit multiline strings that have inline comments (#3956)
- Allow empty first line after block open before a comment or compound statement (#3967)

### Packaging

- Change Dockerfile to hatch + compile black (#3965)

### Integrations

- The summary output for GitHub workflows is now suppressible using the `summary`
  parameter. (#3958)
- Fix the action failing when Black check doesn't pass (#3957)

### Documentation

- It is known Windows documentation CI is broken
  https://github.com/psf/black/issues/3968

## Version 23.10.0

### Stable style

- Fix comments getting removed from inside parenthesized strings (#3909)

### Preview style

- Fix long lines with power operators getting split before the line length (#3942)
- Long type hints are now wrapped in parentheses and properly indented when split across
  multiple lines (#3899)
- Magic trailing commas are now respected in return types. (#3916)
- Require one empty line after module-level docstrings. (#3932)
- Treat raw triple-quoted strings as docstrings (#3947)

### Configuration

- Fix cache versioning logic when `BLACK_CACHE_DIR` is set (#3937)

### Parser

- Fix bug where attributes named `type` were not accepted inside `match` statements
  (#3950)
- Add support for PEP 695 type aliases containing lambdas and other unusual expressions
  (#3949)

### Output

- Black no longer attempts to provide special errors for attempting to format Python 2
  code (#3933)
- Black will more consistently print stacktraces on internal errors in verbose mode
  (#3938)

### Integrations

- The action output displayed in the job summary is now wrapped in Markdown (#3914)

## Version 23.9.1

Due to various issues, the previous release (23.9.0) did not include compiled mypyc
wheels, which make Black significantly faster. These issues have now been fixed, and
this release should come with compiled wheels once again.

There will be no wheels for Python 3.12 due to a bug in mypyc. We will provide 3.12
wheels in a future release as soon as the mypyc bug is fixed.

### Packaging

- Upgrade to mypy 1.5.1 (#3864)

### Performance

- Store raw tuples instead of NamedTuples in Black's cache, improving performance and
  decreasing the size of the cache (#3877)

## Version 23.9.0

### Preview style

- More concise formatting for dummy implementations (#3796)
- In stub files, add a blank line between a statement with a body (e.g an
  `if sys.version_info > (3, x):`) and a function definition on the same level (#3862)
- Fix a bug whereby spaces were removed from walrus operators within subscript(#3823)

### Configuration

- Black now applies exclusion and ignore logic before resolving symlinks (#3846)

### Performance

- Avoid importing `IPython` if notebook cells do not contain magics (#3782)
- Improve caching by comparing file hashes as fallback for mtime and size (#3821)

### _Blackd_

- Fix an issue in `blackd` with single character input (#3558)

### Integrations

- Black now has an
  [official pre-commit mirror](https://github.com/psf/black-pre-commit-mirror). Swapping
  `https://github.com/psf/black` to `https://github.com/psf/black-pre-commit-mirror` in
  your `.pre-commit-config.yaml` will make Black about 2x faster (#3828)
- The `.black.env` folder specified by `ENV_PATH` will now be removed on the completion
  of the GitHub Action (#3759)

## Version 23.7.0

### Highlights

- Runtime support for Python 3.7 has been removed. Formatting 3.7 code will still be
  supported until further notice (#3765)

### Stable style

- Fix a bug where an illegal trailing comma was added to return type annotations using
  PEP 604 unions (#3735)
- Fix several bugs and crashes where comments in stub files were removed or mishandled
  under some circumstances (#3745)
- Fix a crash with multi-line magic comments like `type: ignore` within parentheses
  (#3740)
- Fix error in AST validation when _Black_ removes trailing whitespace in a type comment
  (#3773)

### Preview style

- Implicitly concatenated strings used as function args are no longer wrapped inside
  parentheses (#3640)
- Remove blank lines between a class definition and its docstring (#3692)

### Configuration

- The `--workers` argument to _Black_ can now be specified via the `BLACK_NUM_WORKERS`
  environment variable (#3743)
- `.pytest_cache`, `.ruff_cache` and `.vscode` are now excluded by default (#3691)
- Fix _Black_ not honouring `pyproject.toml` settings when running `--stdin-filename`
  and the `pyproject.toml` found isn't in the current working directory (#3719)
- _Black_ will now error if `exclude` and `extend-exclude` have invalid data types in
  `pyproject.toml`, instead of silently doing the wrong thing (#3764)

### Packaging

- Upgrade mypyc from 0.991 to 1.3 (#3697)
- Remove patching of Click that mitigated errors on Python 3.6 with `LANG=C` (#3768)

### Parser

- Add support for the new PEP 695 syntax in Python 3.12 (#3703)

### Performance

- Speed up _Black_ significantly when the cache is full (#3751)
- Avoid importing `IPython` in a case where we wouldn't need it (#3748)

### Output

- Use aware UTC datetimes internally, avoids deprecation warning on Python 3.12 (#3728)
- Change verbose logging to exactly mirror _Black_'s logic for source discovery (#3749)

### _Blackd_

- The `blackd` argument parser now shows the default values for options in their help
  text (#3712)

### Integrations

- Black is now tested with
  [`PYTHONWARNDEFAULTENCODING = 1`](https://docs.python.org/3/library/io.html#io-encoding-warning)
  (#3763)
- Update GitHub Action to display black output in the job summary (#3688)

### Documentation

- Add a CITATION.cff file to the root of the repository, containing metadata on how to
  cite this software (#3723)
- Update the _classes_ and _exceptions_ documentation in Developer reference to match
  the latest code base (#3755)

## Version 23.3.0

### Highlights

This release fixes a longstanding confusing behavior in Black's GitHub action, where the
version of the action did not determine the version of Black being run (issue #3382). In
addition, there is a small bug fix around imports and a number of improvements to the
preview style.

Please try out the
[preview style](https://black.readthedocs.io/en/stable/the_black_code_style/future_style.html#preview-style)
with `black --preview` and tell us your feedback. All changes in the preview style are
expected to become part of Black's stable style in January 2024.

### Stable style

- Import lines with `# fmt: skip` and `# fmt: off` no longer have an extra blank line
  added when they are right after another import line (#3610)

### Preview style

- Add trailing commas to collection literals even if there's a comment after the last
  entry (#3393)
- `async def`, `async for`, and `async with` statements are now formatted consistently
  compared to their non-async version. (#3609)
- `with` statements that contain two context managers will be consistently wrapped in
  parentheses (#3589)
- Let string splitters respect [East Asian Width](https://www.unicode.org/reports/tr11/)
  (#3445)
- Now long string literals can be split after East Asian commas and periods (`、` U+3001
  IDEOGRAPHIC COMMA, `。` U+3002 IDEOGRAPHIC FULL STOP, & `，` U+FF0C FULLWIDTH COMMA)
  besides before spaces (#3445)
- For stubs, enforce one blank line after a nested class with a body other than just
  `...` (#3564)
- Improve handling of multiline strings by changing line split behavior (#1879)

### Parser

- Added support for formatting files with invalid type comments (#3594)

### Integrations

- Update GitHub Action to use the version of Black equivalent to action's version if
  version input is not specified (#3543)
- Fix missing Python binary path in autoload script for vim (#3508)

### Documentation

- Document that only the most recent release is supported for security issues;
  vulnerabilities should be reported through Tidelift (#3612)

## Version 23.1.0

### Highlights

This is the first release of 2023, and following our
[stability policy](https://black.readthedocs.io/en/stable/the_black_code_style/index.html#stability-policy),
it comes with a number of improvements to our stable style, including improvements to
empty line handling, removal of redundant parentheses in several contexts, and output
that highlights implicitly concatenated strings better.

There are also many changes to the preview style; try out `black --preview` and give us
feedback to help us set the stable style for next year.

In addition to style changes, Black now automatically infers the supported Python
versions from your `pyproject.toml` file, removing the need to set Black's target
versions separately.

### Stable style

- Introduce the 2023 stable style, which incorporates most aspects of last year's
  preview style (#3418). Specific changes:
  - Enforce empty lines before classes and functions with sticky leading comments
    (#3302) (22.12.0)
  - Reformat empty and whitespace-only files as either an empty file (if no newline is
    present) or as a single newline character (if a newline is present) (#3348)
    (22.12.0)
  - Implicitly concatenated strings used as function args are now wrapped inside
    parentheses (#3307) (22.12.0)
  - Correctly handle trailing commas that are inside a line's leading non-nested parens
    (#3370) (22.12.0)
  - `--skip-string-normalization` / `-S` now prevents docstring prefixes from being
    normalized as expected (#3168) (since 22.8.0)
  - When using `--skip-magic-trailing-comma` or `-C`, trailing commas are stripped from
    subscript expressions with more than 1 element (#3209) (22.8.0)
  - Implicitly concatenated strings inside a list, set, or tuple are now wrapped inside
    parentheses (#3162) (22.8.0)
  - Fix a string merging/split issue when a comment is present in the middle of
    implicitly concatenated strings on its own line (#3227) (22.8.0)
  - Docstring quotes are no longer moved if it would violate the line length limit
    (#3044, #3430) (22.6.0)
  - Parentheses around return annotations are now managed (#2990) (22.6.0)
  - Remove unnecessary parentheses around awaited objects (#2991) (22.6.0)
  - Remove unnecessary parentheses in `with` statements (#2926) (22.6.0)
  - Remove trailing newlines after code block open (#3035) (22.6.0)
  - Code cell separators `#%%` are now standardised to `# %%` (#2919) (22.3.0)
  - Remove unnecessary parentheses from `except` statements (#2939) (22.3.0)
  - Remove unnecessary parentheses from tuple unpacking in `for` loops (#2945) (22.3.0)
  - Avoid magic-trailing-comma in single-element subscripts (#2942) (22.3.0)
- Fix a crash when a colon line is marked between `# fmt: off` and `# fmt: on` (#3439)

### Preview style

- Format hex codes in unicode escape sequences in string literals (#2916)
- Add parentheses around `if`-`else` expressions (#2278)
- Improve performance on large expressions that contain many strings (#3467)
- Fix a crash in preview style with assert + parenthesized string (#3415)
- Fix crashes in preview style with walrus operators used in function return annotations
  and except clauses (#3423)
- Fix a crash in preview advanced string processing where mixed implicitly concatenated
  regular and f-strings start with an empty span (#3463)
- Fix a crash in preview advanced string processing where a standalone comment is placed
  before a dict's value (#3469)
- Fix an issue where extra empty lines are added when a decorator has `# fmt: skip`
  applied or there is a standalone comment between decorators (#3470)
- Do not put the closing quotes in a docstring on a separate line, even if the line is
  too long (#3430)
- Long values in dict literals are now wrapped in parentheses; correspondingly
  unnecessary parentheses around short values in dict literals are now removed; long
  string lambda values are now wrapped in parentheses (#3440)
- Fix two crashes in preview style involving edge cases with docstrings (#3451)
- Exclude string type annotations from improved string processing; fix crash when the
  return type annotation is stringified and spans across multiple lines (#3462)
- Wrap multiple context managers in parentheses when targeting Python 3.9+ (#3489)
- Fix several crashes in preview style with walrus operators used in `with` statements
  or tuples (#3473)
- Fix an invalid quote escaping bug in f-string expressions where it produced invalid
  code. Implicitly concatenated f-strings with different quotes can now be merged or
  quote-normalized by changing the quotes used in expressions. (#3509)
- Fix crash on `await (yield)` when Black is compiled with mypyc (#3533)

### Configuration

- Black now tries to infer its `--target-version` from the project metadata specified in
  `pyproject.toml` (#3219)

### Packaging

- Upgrade mypyc from `0.971` to `0.991` so mypycified _Black_ can be built on armv7
  (#3380)
  - This also fixes some crashes while using compiled Black with a debug build of
    CPython
- Drop specific support for the `tomli` requirement on 3.11 alpha releases, working
  around a bug that would cause the requirement not to be installed on any non-final
  Python releases (#3448)
- Black now depends on `packaging` version `22.0` or later. This is required for new
  functionality that needs to parse part of the project metadata (#3219)

### Output

- Calling `black --help` multiple times will return the same help contents each time
  (#3516)
- Verbose logging now shows the values of `pyproject.toml` configuration variables
  (#3392)
- Fix false symlink detection messages in verbose output due to using an incorrect
  relative path to the project root (#3385)

### Integrations

- Move 3.11 CI to normal flow now that all dependencies support 3.11 (#3446)
- Docker: Add new `latest_prerelease` tag automation to follow latest black alpha
  release on docker images (#3465)

### Documentation

- Expand `vim-plug` installation instructions to offer more explicit options (#3468)

## Version 22.12.0

### Preview style

- Enforce empty lines before classes and functions with sticky leading comments (#3302)
- Reformat empty and whitespace-only files as either an empty file (if no newline is
  present) or as a single newline character (if a newline is present) (#3348)
- Implicitly concatenated strings used as function args are now wrapped inside
  parentheses (#3307)
- For assignment statements, prefer splitting the right hand side if the left hand side
  fits on a single line (#3368)
- Correctly handle trailing commas that are inside a line's leading non-nested parens
  (#3370)

### Configuration

- Fix incorrectly applied `.gitignore` rules by considering the `.gitignore` location
  and the relative path to the target file (#3338)
- Fix incorrectly ignoring `.gitignore` presence when more than one source directory is
  specified (#3336)

### Parser

- Parsing support has been added for walruses inside generator expression that are
  passed as function args (for example,
  `any(match := my_re.match(text) for text in texts)`) (#3327).

### Integrations

- Vim plugin: Optionally allow using the system installation of Black via
  `let g:black_use_virtualenv = 0`(#3309)

## Version 22.10.0

### Highlights

- Runtime support for Python 3.6 has been removed. Formatting 3.6 code will still be
  supported until further notice.

### Stable style

- Fix a crash when `# fmt: on` is used on a different block level than `# fmt: off`
  (#3281)

### Preview style

- Fix a crash when formatting some dicts with parenthesis-wrapped long string keys
  (#3262)

### Configuration

- `.ipynb_checkpoints` directories are now excluded by default (#3293)
- Add `--skip-source-first-line` / `-x` option to ignore the first line of source code
  while formatting (#3299)

### Packaging

- Executables made with PyInstaller will no longer crash when formatting several files
  at once on macOS. Native x86-64 executables for macOS are available once again.
  (#3275)
- Hatchling is now used as the build backend. This will not have any effect for users
  who install Black with its wheels from PyPI. (#3233)
- Faster compiled wheels are now available for CPython 3.11 (#3276)

### _Blackd_

- Windows style (CRLF) newlines will be preserved (#3257).

### Integrations

- Vim plugin: add flag (`g:black_preview`) to enable/disable the preview style (#3246)
- Update GitHub Action to support formatting of Jupyter Notebook files via a `jupyter`
  option (#3282)
- Update GitHub Action to support use of version specifiers (e.g. `<23`) for Black
  version (#3265)

## Version 22.8.0

### Highlights

- Python 3.11 is now supported, except for _blackd_ as aiohttp does not support 3.11 as
  of publishing (#3234)
- This is the last release that supports running _Black_ on Python 3.6 (formatting 3.6
  code will continue to be supported until further notice)
- Reword the stability policy to say that we may, in rare cases, make changes that
  affect code that was not previously formatted by _Black_ (#3155)

### Stable style

- Fix an infinite loop when using `# fmt: on/off` in the middle of an expression or code
  block (#3158)
- Fix incorrect handling of `# fmt: skip` on colon (`:`) lines (#3148)
- Comments are no longer deleted when a line had spaces removed around power operators
  (#2874)

### Preview style

- Single-character closing docstring quotes are no longer moved to their own line as
  this is invalid. This was a bug introduced in version 22.6.0. (#3166)
- `--skip-string-normalization` / `-S` now prevents docstring prefixes from being
  normalized as expected (#3168)
- When using `--skip-magic-trailing-comma` or `-C`, trailing commas are stripped from
  subscript expressions with more than 1 element (#3209)
- Implicitly concatenated strings inside a list, set, or tuple are now wrapped inside
  parentheses (#3162)
- Fix a string merging/split issue when a comment is present in the middle of implicitly
  concatenated strings on its own line (#3227)

### _Blackd_

- `blackd` now supports enabling the preview style via the `X-Preview` header (#3217)

### Configuration

- Black now uses the presence of debug f-strings to detect target version (#3215)
- Fix misdetection of project root and verbose logging of sources in cases involving
  `--stdin-filename` (#3216)
- Immediate `.gitignore` files in source directories given on the command line are now
  also respected, previously only `.gitignore` files in the project root and
  automatically discovered directories were respected (#3237)

### Documentation

- Recommend using BlackConnect in IntelliJ IDEs (#3150)

### Integrations

- Vim plugin: prefix messages with `Black: ` so it's clear they come from Black (#3194)
- Docker: changed to a /opt/venv installation + added to PATH to be available to
  non-root users (#3202)

### Output

- Change from deprecated `asyncio.get_event_loop()` to create our event loop which
  removes DeprecationWarning (#3164)
- Remove logging from internal `blib2to3` library since it regularly emits error logs
  about failed caching that can and should be ignored (#3193)

### Parser

- Type comments are now included in the AST equivalence check consistently so accidental
  deletion raises an error. Though type comments can't be tracked when running on PyPy
  3.7 due to standard library limitations. (#2874)

### Performance

- Reduce Black's startup time when formatting a single file by 15-30% (#3211)

## Version 22.6.0

### Style

- Fix unstable formatting involving `#fmt: skip` and `# fmt:skip` comments (notice the
  lack of spaces) (#2970)

### Preview style

- Docstring quotes are no longer moved if it would violate the line length limit (#3044)
- Parentheses around return annotations are now managed (#2990)
- Remove unnecessary parentheses around awaited objects (#2991)
- Remove unnecessary parentheses in `with` statements (#2926)
- Remove trailing newlines after code block open (#3035)

### Integrations

- Add `scripts/migrate-black.py` script to ease introduction of Black to a Git project
  (#3038)

### Output

- Output Python version and implementation as part of `--version` flag (#2997)

### Packaging

- Use `tomli` instead of `tomllib` on Python 3.11 builds where `tomllib` is not
  available (#2987)

### Parser

- [PEP 654](https://peps.python.org/pep-0654/#except) syntax (for example,
  `except *ExceptionGroup:`) is now supported (#3016)
- [PEP 646](https://peps.python.org/pep-0646) syntax (for example,
  `Array[Batch, *Shape]` or `def fn(*args: *T) -> None`) is now supported (#3071)

### Vim Plugin

- Fix `strtobool` function. It didn't parse true/on/false/off. (#3025)

## Version 22.3.0

### Preview style

- Code cell separators `#%%` are now standardised to `# %%` (#2919)
- Remove unnecessary parentheses from `except` statements (#2939)
- Remove unnecessary parentheses from tuple unpacking in `for` loops (#2945)
- Avoid magic-trailing-comma in single-element subscripts (#2942)

### Configuration

- Do not format `__pypackages__` directories by default (#2836)
- Add support for specifying stable version with `--required-version` (#2832).
- Avoid crashing when the user has no homedir (#2814)
- Avoid crashing when md5 is not available (#2905)
- Fix handling of directory junctions on Windows (#2904)

### Documentation

- Update pylint config documentation (#2931)

### Integrations

- Move test to disable plugin in Vim/Neovim, which speeds up loading (#2896)

### Output

- In verbose mode, log when _Black_ is using user-level config (#2861)

### Packaging

- Fix Black to work with Click 8.1.0 (#2966)
- On Python 3.11 and newer, use the standard library's `tomllib` instead of `tomli`
  (#2903)
- `black-primer`, the deprecated internal devtool, has been removed and copied to a
  [separate repository](https://github.com/cooperlees/black-primer) (#2924)

### Parser

- Black can now parse starred expressions in the target of `for` and `async for`
  statements, e.g `for item in *items_1, *items_2: pass` (#2879).

## Version 22.1.0

At long last, _Black_ is no longer a beta product! This is the first non-beta release
and the first release covered by our new
[stability policy](https://black.readthedocs.io/en/stable/the_black_code_style/index.html#stability-policy).

### Highlights

- **Remove Python 2 support** (#2740)
- Introduce the `--preview` flag (#2752)

### Style

- Deprecate `--experimental-string-processing` and move the functionality under
  `--preview` (#2789)
- For stubs, one blank line between class attributes and methods is now kept if there's
  at least one pre-existing blank line (#2736)
- Black now normalizes string prefix order (#2297)
- Remove spaces around power operators if both operands are simple (#2726)
- Work around bug that causes unstable formatting in some cases in the presence of the
  magic trailing comma (#2807)
- Use parentheses for attribute access on decimal float and int literals (#2799)
- Don't add whitespace for attribute access on hexadecimal, binary, octal, and complex
  literals (#2799)
- Treat blank lines in stubs the same inside top-level `if` statements (#2820)
- Fix unstable formatting with semicolons and arithmetic expressions (#2817)
- Fix unstable formatting around magic trailing comma (#2572)

### Parser

- Fix mapping cases that contain as-expressions, like `case {"key": 1 | 2 as password}`
  (#2686)
- Fix cases that contain multiple top-level as-expressions, like `case 1 as a, 2 as b`
  (#2716)
- Fix call patterns that contain as-expressions with keyword arguments, like
  `case Foo(bar=baz as quux)` (#2749)
- Tuple unpacking on `return` and `yield` constructs now implies 3.8+ (#2700)
- Unparenthesized tuples on annotated assignments (e.g
  `values: Tuple[int, ...] = 1, 2, 3`) now implies 3.8+ (#2708)
- Fix handling of standalone `match()` or `case()` when there is a trailing newline or a
  comment inside of the parentheses. (#2760)
- `from __future__ import annotations` statement now implies Python 3.7+ (#2690)

### Performance

- Speed-up the new backtracking parser about 4X in general (enabled when
  `--target-version` is set to 3.10 and higher). (#2728)
- _Black_ is now compiled with [mypyc](https://github.com/mypyc/mypyc) for an overall 2x
  speed-up. 64-bit Windows, MacOS, and Linux (not including musl) are supported. (#1009,
  #2431)

### Configuration

- Do not accept bare carriage return line endings in pyproject.toml (#2408)
- Add configuration option (`python-cell-magics`) to format cells with custom magics in
  Jupyter Notebooks (#2744)
- Allow setting custom cache directory on all platforms with environment variable
  `BLACK_CACHE_DIR` (#2739).
- Enable Python 3.10+ by default, without any extra need to specify
  `--target-version=py310`. (#2758)
- Make passing `SRC` or `--code` mandatory and mutually exclusive (#2804)

### Output

- Improve error message for invalid regular expression (#2678)
- Improve error message when parsing fails during AST safety check by embedding the
  underlying SyntaxError (#2693)
- No longer color diff headers white as it's unreadable in light themed terminals
  (#2691)
- Text coloring added in the final statistics (#2712)
- Verbose mode also now describes how a project root was discovered and which paths will
  be formatted. (#2526)

### Packaging

- All upper version bounds on dependencies have been removed (#2718)
- `typing-extensions` is no longer a required dependency in Python 3.10+ (#2772)
- Set `click` lower bound to `8.0.0` (#2791)

### Integrations

- Update GitHub action to support containerized runs (#2748)

### Documentation

- Change protocol in pip installation instructions to `https://` (#2761)
- Change HTML theme to Furo primarily for its responsive design and mobile support
  (#2793)
- Deprecate the `black-primer` tool (#2809)
- Document Python support policy (#2819)

## Version 21.12b0

### _Black_

- Fix determination of f-string expression spans (#2654)
- Fix bad formatting of error messages about EOF in multi-line statements (#2343)
- Functions and classes in blocks now have more consistent surrounding spacing (#2472)

#### Jupyter Notebook support

- Cell magics are now only processed if they are known Python cell magics. Earlier, all
  cell magics were tokenized, leading to possible indentation errors e.g. with
  `%%writefile`. (#2630)
- Fix assignment to environment variables in Jupyter Notebooks (#2642)

#### Python 3.10 support

- Point users to using `--target-version py310` if we detect 3.10-only syntax (#2668)
- Fix `match` statements with open sequence subjects, like `match a, b:` or
  `match a, *b:` (#2639) (#2659)
- Fix `match`/`case` statements that contain `match`/`case` soft keywords multiple
  times, like `match re.match()` (#2661)
- Fix `case` statements with an inline body (#2665)
- Fix styling of starred expressions inside `match` subject (#2667)
- Fix parser error location on invalid syntax in a `match` statement (#2649)
- Fix Python 3.10 support on platforms without ProcessPoolExecutor (#2631)
- Improve parsing performance on code that uses `match` under `--target-version py310`
  up to ~50% (#2670)

### Packaging

- Remove dependency on `regex` (#2644) (#2663)

## Version 21.11b1

### _Black_

- Bumped regex version minimum to 2021.4.4 to fix Pattern class usage (#2621)

## Version 21.11b0

### _Black_

- Warn about Python 2 deprecation in more cases by improving Python 2 only syntax
  detection (#2592)
- Add experimental PyPy support (#2559)
- Add partial support for the match statement. As it's experimental, it's only enabled
  when `--target-version py310` is explicitly specified (#2586)
- Add support for parenthesized with (#2586)
- Declare support for Python 3.10 for running Black (#2562)

### Integrations

- Fixed vim plugin with Python 3.10 by removing deprecated distutils import (#2610)
- The vim plugin now parses `skip_magic_trailing_comma` from pyproject.toml (#2613)

## Version 21.10b0

### _Black_

- Document stability policy, that will apply for non-beta releases (#2529)
- Add new `--workers` parameter (#2514)
- Fixed feature detection for positional-only arguments in lambdas (#2532)
- Bumped typed-ast version minimum to 1.4.3 for 3.10 compatibility (#2519)
- Fixed a Python 3.10 compatibility issue where the loop argument was still being passed
  even though it has been removed (#2580)
- Deprecate Python 2 formatting support (#2523)

### _Blackd_

- Remove dependency on aiohttp-cors (#2500)
- Bump required aiohttp version to 3.7.4 (#2509)

### _Black-Primer_

- Add primer support for --projects (#2555)
- Print primer summary after individual failures (#2570)

### Integrations

- Allow to pass `target_version` in the vim plugin (#1319)
- Install build tools in docker file and use multi-stage build to keep the image size
  down (#2582)

## Version 21.9b0

### Packaging

- Fix missing modules in self-contained binaries (#2466)
- Fix missing toml extra used during installation (#2475)

## Version 21.8b0

### _Black_

- Add support for formatting Jupyter Notebook files (#2357)
- Move from `appdirs` dependency to `platformdirs` (#2375)
- Present a more user-friendly error if .gitignore is invalid (#2414)
- The failsafe for accidentally added backslashes in f-string expressions has been
  hardened to handle more edge cases during quote normalization (#2437)
- Avoid changing a function return type annotation's type to a tuple by adding a
  trailing comma (#2384)
- Parsing support has been added for unparenthesized walruses in set literals, set
  comprehensions, and indices (#2447).
- Pin `setuptools-scm` build-time dependency version (#2457)
- Exclude typing-extensions version 3.10.0.1 due to it being broken on Python 3.10
  (#2460)

### _Blackd_

- Replace sys.exit(-1) with raise ImportError as it plays more nicely with tools that
  scan installed packages (#2440)

### Integrations

- The provided pre-commit hooks no longer specify `language_version` to avoid overriding
  `default_language_version` (#2430)

## Version 21.7b0

### _Black_

- Configuration files using TOML features higher than spec v0.5.0 are now supported
  (#2301)
- Add primer support and test for code piped into black via STDIN (#2315)
- Fix internal error when `FORCE_OPTIONAL_PARENTHESES` feature is enabled (#2332)
- Accept empty stdin (#2346)
- Provide a more useful error when parsing fails during AST safety checks (#2304)

### Docker

- Add new `latest_release` tag automation to follow latest black release on docker
  images (#2374)

### Integrations

- The vim plugin now searches upwards from the directory containing the current buffer
  instead of the current working directory for pyproject.toml. (#1871)
- The vim plugin now reads the correct string normalization option in pyproject.toml
  (#1869)
- The vim plugin no longer crashes Black when there's boolean values in pyproject.toml
  (#1869)

## Version 21.6b0

### _Black_

- Fix failure caused by `fmt: skip` and indentation (#2281)
- Account for += assignment when deciding whether to split string (#2312)
- Correct max string length calculation when there are string operators (#2292)
- Fixed option usage when using the `--code` flag (#2259)
- Do not call `uvloop.install()` when _Black_ is used as a library (#2303)
- Added `--required-version` option to require a specific version to be running (#2300)
- Fix incorrect custom breakpoint indices when string group contains fake f-strings
  (#2311)
- Fix regression where `R` prefixes would be lowercased for docstrings (#2285)
- Fix handling of named escapes (`\N{...}`) when `--experimental-string-processing` is
  used (#2319)

### Integrations

- The official Black action now supports choosing what version to use, and supports the
  major 3 OSes. (#1940)

## Version 21.5b2

### _Black_

- A space is no longer inserted into empty docstrings (#2249)
- Fix handling of .gitignore files containing non-ASCII characters on Windows (#2229)
- Respect `.gitignore` files in all levels, not only `root/.gitignore` file (apply
  `.gitignore` rules like `git` does) (#2225)
- Restored compatibility with Click 8.0 on Python 3.6 when LANG=C used (#2227)
- Add extra uvloop install + import support if in python env (#2258)
- Fix --experimental-string-processing crash when matching parens are not found (#2283)
- Make sure to split lines that start with a string operator (#2286)
- Fix regular expression that black uses to identify f-expressions (#2287)

### _Blackd_

- Add a lower bound for the `aiohttp-cors` dependency. Only 0.4.0 or higher is
  supported. (#2231)

### Packaging

- Release self-contained x86_64 MacOS binaries as part of the GitHub release pipeline
  (#2198)
- Always build binaries with the latest available Python (#2260)

### Documentation

- Add discussion of magic comments to FAQ page (#2272)
- `--experimental-string-processing` will be enabled by default in the future (#2273)
- Fix typos discovered by codespell (#2228)
- Fix Vim plugin installation instructions. (#2235)
- Add new Frequently Asked Questions page (#2247)
- Fix encoding + symlink issues preventing proper build on Windows (#2262)

## Version 21.5b1

### _Black_

- Refactor `src/black/__init__.py` into many files (#2206)

### Documentation

- Replaced all remaining references to the
  [`master`](https://github.com/psf/black/tree/main) branch with the
  [`main`](https://github.com/psf/black/tree/main) branch. Some additional changes in
  the source code were also made. (#2210)
- Significantly reorganized the documentation to make much more sense. Check them out by
  heading over to [the stable docs on RTD](https://black.readthedocs.io/en/stable/).
  (#2174)

## Version 21.5b0

### _Black_

- Set `--pyi` mode if `--stdin-filename` ends in `.pyi` (#2169)
- Stop detecting target version as Python 3.9+ with pre-PEP-614 decorators that are
  being called but with no arguments (#2182)

### _Black-Primer_

- Add `--no-diff` to black-primer to suppress formatting changes (#2187)

## Version 21.4b2

### _Black_

- Fix crash if the user configuration directory is inaccessible. (#2158)

- Clarify
  [circumstances](https://github.com/psf/black/blob/master/docs/the_black_code_style.md#pragmatism)
  in which _Black_ may change the AST (#2159)

- Allow `.gitignore` rules to be overridden by specifying `exclude` in `pyproject.toml`
  or on the command line. (#2170)

### _Packaging_

- Install `primer.json` (used by `black-primer` by default) with black. (#2154)

## Version 21.4b1

### _Black_

- Fix crash on docstrings ending with "\\ ". (#2142)

- Fix crash when atypical whitespace is cleaned out of dostrings (#2120)

- Reflect the `--skip-magic-trailing-comma` and `--experimental-string-processing` flags
  in the name of the cache file. Without this fix, changes in these flags would not take
  effect if the cache had already been populated. (#2131)

- Don't remove necessary parentheses from assignment expression containing assert /
  return statements. (#2143)

### _Packaging_

- Bump pathspec to >= 0.8.1 to solve invalid .gitignore exclusion handling

## Version 21.4b0

### _Black_

- Fixed a rare but annoying formatting instability created by the combination of
  optional trailing commas inserted by `Black` and optional parentheses looking at
  pre-existing "magic" trailing commas. This fixes issue #1629 and all of its many many
  duplicates. (#2126)

- `Black` now processes one-line docstrings by stripping leading and trailing spaces,
  and adding a padding space when needed to break up """". (#1740)

- `Black` now cleans up leading non-breaking spaces in comments (#2092)

- `Black` now respects `--skip-string-normalization` when normalizing multiline
  docstring quotes (#1637)

- `Black` no longer removes all empty lines between non-function code and decorators
  when formatting typing stubs. Now `Black` enforces a single empty line. (#1646)

- `Black` no longer adds an incorrect space after a parenthesized assignment expression
  in if/while statements (#1655)

- Added `--skip-magic-trailing-comma` / `-C` to avoid using trailing commas as a reason
  to split lines (#1824)

- fixed a crash when PWD=/ on POSIX (#1631)

- fixed "I/O operation on closed file" when using --diff (#1664)

- Prevent coloured diff output being interleaved with multiple files (#1673)

- Added support for PEP 614 relaxed decorator syntax on python 3.9 (#1711)

- Added parsing support for unparenthesized tuples and yield expressions in annotated
  assignments (#1835)

- added `--extend-exclude` argument (PR #2005)

- speed up caching by avoiding pathlib (#1950)

- `--diff` correctly indicates when a file doesn't end in a newline (#1662)

- Added `--stdin-filename` argument to allow stdin to respect `--force-exclude` rules
  (#1780)

- Lines ending with `fmt: skip` will now be not formatted (#1800)

- PR #2053: Black no longer relies on typed-ast for Python 3.8 and higher

- PR #2053: Python 2 support is now optional, install with
  `python3 -m pip install black[python2]` to maintain support.

- Exclude `venv` directory by default (#1683)

- Fixed "Black produced code that is not equivalent to the source" when formatting
  Python 2 docstrings (#2037)

### _Packaging_

- Self-contained native _Black_ binaries are now provided for releases via GitHub
  Releases (#1743)

## Version 20.8b1

### _Packaging_

- explicitly depend on Click 7.1.2 or newer as `Black` no longer works with versions
  older than 7.0

## Version 20.8b0

### _Black_

- re-implemented support for explicit trailing commas: now it works consistently within
  any bracket pair, including nested structures (#1288 and duplicates)

- `Black` now reindents docstrings when reindenting code around it (#1053)

- `Black` now shows colored diffs (#1266)

- `Black` is now packaged using 'py3' tagged wheels (#1388)

- `Black` now supports Python 3.8 code, e.g. star expressions in return statements
  (#1121)

- `Black` no longer normalizes capital R-string prefixes as those have a
  community-accepted meaning (#1244)

- `Black` now uses exit code 2 when specified configuration file doesn't exit (#1361)

- `Black` now works on AWS Lambda (#1141)

- added `--force-exclude` argument (#1032)

- removed deprecated `--py36` option (#1236)

- fixed `--diff` output when EOF is encountered (#526)

- fixed `# fmt: off` handling around decorators (#560)

- fixed unstable formatting with some `# type: ignore` comments (#1113)

- fixed invalid removal on organizing brackets followed by indexing (#1575)

- introduced `black-primer`, a CI tool that allows us to run regression tests against
  existing open source users of Black (#1402)

- introduced property-based fuzzing to our test suite based on Hypothesis and
  Hypothersmith (#1566)

- implemented experimental and disabled by default long string rewrapping (#1132),
  hidden under a `--experimental-string-processing` flag while it's being worked on;
  this is an undocumented and unsupported feature, you lose Internet points for
  depending on it (#1609)

### Vim plugin

- prefer virtualenv packages over global packages (#1383)

## Version 19.10b0

- added support for PEP 572 assignment expressions (#711)

- added support for PEP 570 positional-only arguments (#943)

- added support for async generators (#593)

- added support for pre-splitting collections by putting an explicit trailing comma
  inside (#826)

- added `black -c` as a way to format code passed from the command line (#761)

- --safe now works with Python 2 code (#840)

- fixed grammar selection for Python 2-specific code (#765)

- fixed feature detection for trailing commas in function definitions and call sites
  (#763)

- `# fmt: off`/`# fmt: on` comment pairs placed multiple times within the same block of
  code now behave correctly (#1005)

- _Black_ no longer crashes on Windows machines with more than 61 cores (#838)

- _Black_ no longer crashes on standalone comments prepended with a backslash (#767)

- _Black_ no longer crashes on `from` ... `import` blocks with comments (#829)

- _Black_ no longer crashes on Python 3.7 on some platform configurations (#494)

- _Black_ no longer fails on comments in from-imports (#671)

- _Black_ no longer fails when the file starts with a backslash (#922)

- _Black_ no longer merges regular comments with type comments (#1027)

- _Black_ no longer splits long lines that contain type comments (#997)

- removed unnecessary parentheses around `yield` expressions (#834)

- added parentheses around long tuples in unpacking assignments (#832)

- added parentheses around complex powers when they are prefixed by a unary operator
  (#646)

- fixed bug that led _Black_ format some code with a line length target of 1 (#762)

- _Black_ no longer introduces quotes in f-string subexpressions on string boundaries
  (#863)

- if _Black_ puts parenthesis around a single expression, it moves comments to the
  wrapped expression instead of after the brackets (#872)

- `blackd` now returns the version of _Black_ in the response headers (#1013)

- `blackd` can now output the diff of formats on source code when the `X-Diff` header is
  provided (#969)

## Version 19.3b0

- new option `--target-version` to control which Python versions _Black_-formatted code
  should target (#618)

- deprecated `--py36` (use `--target-version=py36` instead) (#724)

- _Black_ no longer normalizes numeric literals to include `_` separators (#696)

- long `del` statements are now split into multiple lines (#698)

- type comments are no longer mangled in function signatures

- improved performance of formatting deeply nested data structures (#509)

- _Black_ now properly formats multiple files in parallel on Windows (#632)

- _Black_ now creates cache files atomically which allows it to be used in parallel
  pipelines (like `xargs -P8`) (#673)

- _Black_ now correctly indents comments in files that were previously formatted with
  tabs (#262)

- `blackd` now supports CORS (#622)

## Version 18.9b0

- numeric literals are now formatted by _Black_ (#452, #461, #464, #469):
  - numeric literals are normalized to include `_` separators on Python 3.6+ code

  - added `--skip-numeric-underscore-normalization` to disable the above behavior and
    leave numeric underscores as they were in the input

  - code with `_` in numeric literals is recognized as Python 3.6+

  - most letters in numeric literals are lowercased (e.g., in `1e10`, `0x01`)

  - hexadecimal digits are always uppercased (e.g. `0xBADC0DE`)

- added `blackd`, see
  [its documentation](https://github.com/psf/black/blob/18.9b0/README.md#blackd) for
  more info (#349)

- adjacent string literals are now correctly split into multiple lines (#463)

- trailing comma is now added to single imports that don't fit on a line (#250)

- cache is now populated when `--check` is successful for a file which speeds up
  consecutive checks of properly formatted unmodified files (#448)

- whitespace at the beginning of the file is now removed (#399)

- fixed mangling [pweave](http://mpastell.com/pweave/) and
  [Spyder IDE](https://www.spyder-ide.org/) special comments (#532)

- fixed unstable formatting when unpacking big tuples (#267)

- fixed parsing of `__future__` imports with renames (#389)

- fixed scope of `# fmt: off` when directly preceding `yield` and other nodes (#385)

- fixed formatting of lambda expressions with default arguments (#468)

- fixed `async for` statements: _Black_ no longer breaks them into separate lines (#372)

- note: the Vim plugin stopped registering `,=` as a default chord as it turned out to
  be a bad idea (#415)

## Version 18.6b4

- hotfix: don't freeze when multiple comments directly precede `# fmt: off` (#371)

## Version 18.6b3

- typing stub files (`.pyi`) now have blank lines added after constants (#340)

- `# fmt: off` and `# fmt: on` are now much more dependable:
  - they now work also within bracket pairs (#329)

  - they now correctly work across function/class boundaries (#335)

  - they now work when an indentation block starts with empty lines or misaligned
    comments (#334)

- made Click not fail on invalid environments; note that Click is right but the
  likelihood we'll need to access non-ASCII file paths when dealing with Python source
  code is low (#277)

- fixed improper formatting of f-strings with quotes inside interpolated expressions
  (#322)

- fixed unnecessary slowdown when long list literals where found in a file

- fixed unnecessary slowdown on AST nodes with very many siblings

- fixed cannibalizing backslashes during string normalization

- fixed a crash due to symbolic links pointing outside of the project directory (#338)

## Version 18.6b2

- added `--config` (#65)

- added `-h` equivalent to `--help` (#316)

- fixed improper unmodified file caching when `-S` was used

- fixed extra space in string unpacking (#305)

- fixed formatting of empty triple quoted strings (#313)

- fixed unnecessary slowdown in comment placement calculation on lines without comments

## Version 18.6b1

- hotfix: don't output human-facing information on stdout (#299)

- hotfix: don't output cake emoji on non-zero return code (#300)

## Version 18.6b0

- added `--include` and `--exclude` (#270)

- added `--skip-string-normalization` (#118)

- added `--verbose` (#283)

- the header output in `--diff` now actually conforms to the unified diff spec

- fixed long trivial assignments being wrapped in unnecessary parentheses (#273)

- fixed unnecessary parentheses when a line contained multiline strings (#232)

- fixed stdin handling not working correctly if an old version of Click was used (#276)

- _Black_ now preserves line endings when formatting a file in place (#258)

## Version 18.5b1

- added `--pyi` (#249)

- added `--py36` (#249)

- Python grammar pickle caches are stored with the formatting caches, making _Black_
  work in environments where site-packages is not user-writable (#192)

- _Black_ now enforces a PEP 257 empty line after a class-level docstring (and/or
  fields) and the first method

- fixed invalid code produced when standalone comments were present in a trailer that
  was omitted from line splitting on a large expression (#237)

- fixed optional parentheses being removed within `# fmt: off` sections (#224)

- fixed invalid code produced when stars in very long imports were incorrectly wrapped
  in optional parentheses (#234)

- fixed unstable formatting when inline comments were moved around in a trailer that was
  omitted from line splitting on a large expression (#238)

- fixed extra empty line between a class declaration and the first method if no class
  docstring or fields are present (#219)

- fixed extra empty line between a function signature and an inner function or inner
  class (#196)

## Version 18.5b0

- call chains are now formatted according to the
  [fluent interfaces](https://en.wikipedia.org/wiki/Fluent_interface) style (#67)

- data structure literals (tuples, lists, dictionaries, and sets) are now also always
  exploded like imports when they don't fit in a single line (#152)

- slices are now formatted according to PEP 8 (#178)

- parentheses are now also managed automatically on the right-hand side of assignments
  and return statements (#140)

- math operators now use their respective priorities for delimiting multiline
  expressions (#148)

- optional parentheses are now omitted on expressions that start or end with a bracket
  and only contain a single operator (#177)

- empty parentheses in a class definition are now removed (#145, #180)

- string prefixes are now standardized to lowercase and `u` is removed on Python 3.6+
  only code and Python 2.7+ code with the `unicode_literals` future import (#188, #198,
  #199)

- typing stub files (`.pyi`) are now formatted in a style that is consistent with PEP
  484 (#207, #210)

- progress when reformatting many files is now reported incrementally

- fixed trailers (content with brackets) being unnecessarily exploded into their own
  lines after a dedented closing bracket (#119)

- fixed an invalid trailing comma sometimes left in imports (#185)

- fixed non-deterministic formatting when multiple pairs of removable parentheses were
  used (#183)

- fixed multiline strings being unnecessarily wrapped in optional parentheses in long
  assignments (#215)

- fixed not splitting long from-imports with only a single name

- fixed Python 3.6+ file discovery by also looking at function calls with unpacking.
  This fixed non-deterministic formatting if trailing commas where used both in function
  signatures with stars and function calls with stars but the former would be
  reformatted to a single line.

- fixed crash on dealing with optional parentheses (#193)

- fixed "is", "is not", "in", and "not in" not considered operators for splitting
  purposes

- fixed crash when dead symlinks where encountered

## Version 18.4a4

- don't populate the cache on `--check` (#175)

## Version 18.4a3

- added a "cache"; files already reformatted that haven't changed on disk won't be
  reformatted again (#109)

- `--check` and `--diff` are no longer mutually exclusive (#149)

- generalized star expression handling, including double stars; this fixes
  multiplication making expressions "unsafe" for trailing commas (#132)

- _Black_ no longer enforces putting empty lines behind control flow statements (#90)

- _Black_ now splits imports like "Mode 3 + trailing comma" of isort (#127)

- fixed comment indentation when a standalone comment closes a block (#16, #32)

- fixed standalone comments receiving extra empty lines if immediately preceding a
  class, def, or decorator (#56, #154)

- fixed `--diff` not showing entire path (#130)

- fixed parsing of complex expressions after star and double stars in function calls
  (#2)

- fixed invalid splitting on comma in lambda arguments (#133)

- fixed missing splits of ternary expressions (#141)

## Version 18.4a2

- fixed parsing of unaligned standalone comments (#99, #112)

- fixed placement of dictionary unpacking inside dictionary literals (#111)

- Vim plugin now works on Windows, too

- fixed unstable formatting when encountering unnecessarily escaped quotes in a string
  (#120)

## Version 18.4a1

- added `--quiet` (#78)

- added automatic parentheses management (#4)

- added [pre-commit](https://pre-commit.com) integration (#103, #104)

- fixed reporting on `--check` with multiple files (#101, #102)

- fixed removing backslash escapes from raw strings (#100, #105)

## Version 18.4a0

- added `--diff` (#87)

- add line breaks before all delimiters, except in cases like commas, to better comply
  with PEP 8 (#73)

- standardize string literals to use double quotes (almost) everywhere (#75)

- fixed handling of standalone comments within nested bracketed expressions; _Black_
  will no longer produce super long lines or put all standalone comments at the end of
  the expression (#22)

- fixed 18.3a4 regression: don't crash and burn on empty lines with trailing whitespace
  (#80)

- fixed 18.3a4 regression: `# yapf: disable` usage as trailing comment would cause
  _Black_ to not emit the rest of the file (#95)

- when CTRL+C is pressed while formatting many files, _Black_ no longer freaks out with
  a flurry of asyncio-related exceptions

- only allow up to two empty lines on module level and only single empty lines within
  functions (#74)

## Version 18.3a4

- `# fmt: off` and `# fmt: on` are implemented (#5)

- automatic detection of deprecated Python 2 forms of print statements and exec
  statements in the formatted file (#49)

- use proper spaces for complex expressions in default values of typed function
  arguments (#60)

- only return exit code 1 when --check is used (#50)

- don't remove single trailing commas from square bracket indexing (#59)

- don't omit whitespace if the previous factor leaf wasn't a math operator (#55)

- omit extra space in kwarg unpacking if it's the first argument (#46)

- omit extra space in
  [Sphinx auto-attribute comments](http://www.sphinx-doc.org/en/stable/ext/autodoc.html#directive-autoattribute)
  (#68)

## Version 18.3a3

- don't remove single empty lines outside of bracketed expressions (#19)

- added ability to pipe formatting from stdin to stdin (#25)

- restored ability to format code with legacy usage of `async` as a name (#20, #42)

- even better handling of numpy-style array indexing (#33, again)

## Version 18.3a2

- changed positioning of binary operators to occur at beginning of lines instead of at
  the end, following
  [a recent change to PEP 8](https://github.com/python/peps/commit/c59c4376ad233a62ca4b3a6060c81368bd21e85b)
  (#21)

- ignore empty bracket pairs while splitting. This avoids very weirdly looking
  formattings (#34, #35)

- remove a trailing comma if there is a single argument to a call

- if top level functions were separated by a comment, don't put four empty lines after
  the upper function

- fixed unstable formatting of newlines with imports

- fixed unintentional folding of post scriptum standalone comments into last statement
  if it was a simple statement (#18, #28)

- fixed missing space in numpy-style array indexing (#33)

- fixed spurious space after star-based unary expressions (#31)

## Version 18.3a1

- added `--check`

- only put trailing commas in function signatures and calls if it's safe to do so. If
  the file is Python 3.6+ it's always safe, otherwise only safe if there are no `*args`
  or `**kwargs` used in the signature or call. (#8)

- fixed invalid spacing of dots in relative imports (#6, #13)

- fixed invalid splitting after comma on unpacked variables in for-loops (#23)

- fixed spurious space in parenthesized set expressions (#7)

- fixed spurious space after opening parentheses and in default arguments (#14, #17)

- fixed spurious space after unary operators when the operand was a complex expression
  (#15)

## Version 18.3a0

- first published version, Happy 🍰 Day 2018!

- alpha quality

- date-versioned (see: <https://calver.org/>)
