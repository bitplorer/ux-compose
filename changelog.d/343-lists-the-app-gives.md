- `MultiSelect(value=["three"])` starts again: a list as the start value of a state. Each visitor starts from a copy. A state with `backend=` still needs a tuple, as nothing copies its start value yet.
- A list inside a named tuple works in an input: `FormLayout(fields=[Field("size", "Size", choices=[...])])`. An action can only read it.
- `render` gets its own copy of the lists and dicts of its inputs. Until now `options.append(...)` in it was in the next paint too.
  The same holds for the default of an input that the `render` of a subclass leaves out.
