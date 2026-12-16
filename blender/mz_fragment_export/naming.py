"""What a collection under Export publishes, read from its name. No Blender here, so it's tested outside it.

A collection's name is the file's identity, in the filename grammar:

    <fragment>[_<variant>][_<purpose>]        env-column, env-column_render, env-column_damaged_proxy

and it writes <fragment>_geo_<variant | default>[_<purpose>].usdc, the same file mz_fragment_rop writes for
those fields. The prim the collection becomes under /Root is named after the fragment in PascalCase
(env-column -> EnvColumn), so every variant and purpose of a fragment has the same prim paths, and one
binding fits them all.
"""
import re

TOKEN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
VARIANT = re.compile(r"^[A-Za-z0-9]+$")
PRIM = re.compile(r"^[A-Z][A-Za-z0-9]*$")          # the vault's Prim names: PascalCase, no underscores
PURPOSES = ("render", "proxy")
RESERVED = ("default",) + PURPOSES

GRAMMAR = "<fragment>[_<variant>][_<purpose>], like env-column_damaged_render"


def parse(name):
    """{fragment, variant, purpose} from a collection name, or ValueError saying what's wrong."""
    tokens = name.split("_")
    if not 1 <= len(tokens) <= 3:
        raise ValueError(f"'{name}' isn't a file name: name the collection {GRAMMAR}.")
    fragment, variant, purpose = tokens[0], "", ""
    rest = tokens[1:]
    if rest and rest[-1] in PURPOSES:
        purpose = rest.pop()
    if rest:
        variant = rest.pop(0)
    if rest:
        raise ValueError(f"'{name}': the last part must be render or proxy when there are three. "
                         f"Name the collection {GRAMMAR}.")
    if not TOKEN.match(fragment):
        raise ValueError(f"'{name}': the fragment '{fragment}' must be lowercase words joined by hyphens, "
                         "like env-column.")
    if variant and not VARIANT.match(variant):
        raise ValueError(f"'{name}': the variant '{variant}' must be letters and digits only.")
    if variant.lower() in RESERVED:
        raise ValueError(f"'{name}': '{variant}' can't be a variant name. A collection without a variant "
                         "writes the default file.")
    return {"fragment": fragment, "variant": variant, "purpose": purpose}


def default_prim_name(fragment):
    """env-column -> EnvColumn."""
    return "".join(w[:1].upper() + w[1:] for w in fragment.split("-"))


def bad_prim_names(names):
    """The names that break the vault's Prim names rule."""
    return [n for n in names if not PRIM.match(n)]
