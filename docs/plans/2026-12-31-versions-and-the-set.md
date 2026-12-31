# Versions and the set

> A plan. Tracking issue: [#272](https://github.com/bitplorer/ux-compose/issues/272).

Today each library names the others by commit, so one change in ux-valio needs a PR in ux-dom,
ux-compose, ux-components, ux-bridges and ux-rtc, one after the other. pip and uv both refuse
two different commits of one library in one environment.

- A **version number** says what changed.
- **The set** is one file in ux-compose with the commits that are tested together.

The repositories stay separate, and the packages are not on PyPI yet.

## Step 1: a new number for every library

One PR per repository. It changes the number everywhere it stands and gives the changelog a
section with that number.

| Library | From | To | Why |
|---|---|---|---|
| ux-valio | 0.2.0 | 0.3.0 | breaking changes; `native/` gets the same number |
| ux-dom | 0.2.0 | 0.3.0 | breaking changes |
| ux-channel | 0.1.2 | 0.2.0 | breaking changes |
| ux-behavior | 0.4.1 | 0.5.0 | breaking changes |
| ux-motion | 1.4.0 | 1.4.1 | fixes only |
| ux-compose | 0.2.0 | 0.3.0 | breaking changes |
| ux-components | 0.1.0 | 0.2.0 | inputs moved from the constructor to `render` |
| ux-bridges, ux-rtc | 0.1.0 | 0.2.0 | the first numbers with a changelog |
| ux-space | 0.1.0a1 | 0.1.0a2 | still an alpha |

The order: ux-valio, then ux-dom with the new ux-valio commit, then ux-channel, ux-behavior and
ux-motion, then ux-compose, and last ux-components, ux-bridges, ux-rtc and ux-space.

ux-dom, ux-channel and ux-compose have one changelog file per PR in `changelog.d/`. ux-dom has a
script that puts them under the new number. In the other two the bullets are moved as they are,
and the files are deleted. ux-components, ux-bridges and ux-rtc get their first `CHANGELOG.md`.

Afterwards, a PR that breaks something raises the number (the middle one below 1.0, else the
first one), unless it has already gone up since the commit in the set.

## Step 2: the set

- **The file:** `src/ux_compose/set.txt`, part of the package. One line for each of ux-valio,
  ux-dom, ux-channel, ux-behavior and ux-motion: `name @ git+https://github.com/bitplorer/…@commit`.
  The first set has the commits of step 1.
- **ux-valio** has the commit that the ux-dom of the set names, or the set cannot be installed.
  A test compares the two. So until step 3 a change in ux-valio still needs a PR in ux-dom first.
- **`uxcompose create-app`** writes these lines and the one of ux-compose into
  `requirements.txt`. `uxcompose build` compares all of them with what is running.
- **`uxcompose doctor`** reports a ux library that came neither from `github.com/bitplorer`
  nor from a local checkout, also when the install has no address at all. It says nothing about a
  library that is not installed.
- **CI** installs from the set, and fails if a ux library is resolved from an index.
- **One place for the commits:** they leave the Makefile, the docs and `test_hard_deps.py`.
  `pyproject.toml` keeps its own until step 3, and a test compares the two.

### A PR that needs a PR of another library

It carries a file `needs.txt` with that commit:

```text
ux-dom @ git+https://github.com/bitplorer/ux-dom.git@<commit of the other PR>
```

CI installs the set with `needs.txt` as an override. A job of its own stays red while the file
exists, and nothing is merged with it. When the other PR is on main, its commit goes into the
set and the file goes.

## Step 3: at the first release

Libraries keep the commits until the first release. Then they name only the lowest version that
works, such as `ux-dom>=0.3.0`, and the lines of the set become versions. An upper limit is
added only for a version that is known to break something.

- **ux-dom** goes first, with ux-valio. Its `pyproject.toml` gets a `[project]` table with
  the lower limit, which is what Poetry publishes. The commit stays in `[tool.poetry]` for its
  own tests.
- **ux-compose** next: the lower limits, and the set with that ux-dom, in one PR.
- **The others** in any order. Their CI installs the set of one ux-compose commit, which is only
  what they test with.
- **The nightly run** of all newest mains loses the step that compares the commits.

## Order

The eighth common pin, step 1, step 2, and step 3 at the first release.