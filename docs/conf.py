# Configuration file for the Sphinx documentation builder.
#
# For the full list of built-in configuration values, see the documentation:
# https://www.sphinx-doc.org/en/master/usage/configuration.html

# -- Project information -----------------------------------------------------
# https://www.sphinx-doc.org/en/master/usage/configuration.html#project-information

import os
import sys

sys.path.insert(0, os.path.abspath("../src"))

project = "rcdesign"
copyright = "2025, Satish Annigeri"
author = "Satish Annigeri"
release = "0.6.0"

# -- General configuration ---------------------------------------------------
# https://www.sphinx-doc.org/en/master/usage/configuration.html#general-configuration

extensions = [
    "sphinx.ext.autodoc",
    "sphinx_tabs.tabs",
    "sphinx.ext.napoleon",
]
autodoc_member_order = "bysource"

templates_path = ["_templates"]
exclude_patterns = ["_build", "Thumbs.db", ".DS_Store"]


# -- Options for HTML output -------------------------------------------------
# https://www.sphinx-doc.org/en/master/usage/configuration.html#options-for-html-output

html_theme = "sphinx_rtd_theme"
html_theme_options = {
    "collapse_navigation": False,
    "navigation_depth": 3,
    "sticky_navigation": True,
}
html_static_path = ["_static"]
html_favicon = "_static/rcbeam.ico"

autodoc_default_options = {
    "members": True,
    "undoc-members": True,  # Include undocumented members
}

napoleon_google_docstring = True
napoleon_numpy_docstring = False
autoapi_root = "docs/source/api"

# List attributes as part of the class, since autodoc also gives each one its own entry
napoleon_use_ivar = True
