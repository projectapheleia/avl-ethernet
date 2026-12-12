# Configuration file for the Sphinx documentation builder.
#
# For the full list of built-in configuration values, see the documentation:
# https://www.sphinx-doc.org/en/master/usage/configuration.html
import os
import sys

sys.path.insert(0, os.path.abspath('../..'))

# AVL's log handler stamps every log record with the simulation time, which cocotb
# cannot provide outside a simulator (Sphinx itself emits log records). Report time 0.
import cocotb.simtime  # noqa: E402
import cocotb.utils  # noqa: E402

cocotb.simtime.get_sim_time = cocotb.utils.get_sim_time = lambda *args, **kwargs: 0

import avl  # noqa: E402
import cocotb.handle  # noqa: E402

# The checker page includes the rule list, rendered from avl_ethernet.RULES
sys.path.insert(0, os.path.abspath('../tools'))
import rule_table  # noqa: E402
from sphinx.ext.intersphinx import resolve_reference_any_inventory  # noqa: E402

with open(rule_table.OUT, 'w') as _f:
    _f.write(rule_table.render())

# -- Project information -----------------------------------------------------

project = 'avl-ethernet'
copyright = '2026, apheleia'
author = 'apheleia'
release = '0.1.0'

# -- General configuration ---------------------------------------------------

extensions = [
    'sphinx.ext.autodoc',
    'sphinx.ext.viewcode',
    'sphinx.ext.graphviz',
    'sphinx.ext.inheritance_diagram',
    'sphinx.ext.intersphinx',
    'sphinxcontrib.wavedrom',
]

# Render wavedrom diagrams to SVG at build time (no JavaScript in the pages).
render_using_wavedrompy = True
wavedrom_html_jsinline = False

# Classes of Python, cocotb and AVL are linked to their own documentation
intersphinx_mapping = {
    'python': ('https://docs.python.org/3', None),
    'cocotb': ('https://docs.cocotb.org/en/stable', None),
    'avl': ('https://avl-core.readthedocs.io/en/latest', None),
}

templates_path = ['_templates']
exclude_patterns = []

autodoc_default_options = {
    'members': True,
    'member-order': 'bysource',
    'special-members': '__init__',
    'private-members': True,
    'undoc-members': True,
    'exclude-members': '__weakref__'
}

autodoc_typehints = "description"

# -- Options for HTML output -------------------------------------------------

graphviz_output_format = 'svg'
html_theme = 'sphinx_rtd_theme'

master_doc = 'index'


def skip_private_members(app, what, name, obj, skip, options):
    # Skip members that start with a single underscore, but not dunder methods
    if name.startswith('_') and not name.startswith('__'):
        return True
    return skip


def qualify_reference(app, env, node, contnode):
    # A type hint names a class as the code does: avl.Component, or HierarchyObject after
    # its import. The documentation of AVL and cocotb lists each class under the module
    # that defines it, so the name is replaced by that one and looked up again.
    target = node.get('reftarget', '')
    if node.get('refdomain') != 'py':
        return None
    obj = getattr(avl, target[4:], None) if target.startswith('avl.') else getattr(cocotb.handle, target, None)
    if not isinstance(obj, type) or f'{obj.__module__}.{obj.__qualname__}' == target:
        return None
    node['reftarget'] = f'{obj.__module__}.{obj.__qualname__}'
    return resolve_reference_any_inventory(env, True, node, contnode)


def setup(app):
    app.connect("autodoc-skip-member", skip_private_members)
    app.connect("missing-reference", qualify_reference)
