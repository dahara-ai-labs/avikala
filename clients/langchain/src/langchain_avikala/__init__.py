"""A LangChain document loader that reads PDF, PNG and JPEG documents with
Avikala, on this computer or through a server, and says which page each piece is
from and what was not read.

A **piece** is what LangChain calls a ``Document``; here a document is the file
that is read.
"""

from langchain_avikala._errors import DocumentNotReadError, LoaderSetupError
from langchain_avikala._loader import AvikalaLoader

__all__ = ["AvikalaLoader", "DocumentNotReadError", "LoaderSetupError"]
