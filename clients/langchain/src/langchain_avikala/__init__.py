"""A LangChain document loader that reads PDF, PNG and JPEG documents with
Avikala, on this computer or through a server. A piece for a page or an element
says which page it is from, and what is known not to have been read is marked.

A **piece** is what LangChain calls a ``Document``; here a document is the file
that is read.
"""

from langchain_avikala._errors import DocumentNotReadError, LoaderSetupError
from langchain_avikala._loader import AvikalaLoader

__all__ = ["AvikalaLoader", "DocumentNotReadError", "LoaderSetupError"]
