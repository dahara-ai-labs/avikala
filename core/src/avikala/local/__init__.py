"""The local **engine**: what ``avikala setup`` fetches, and what ``avikala
parse`` starts when it is given no engine's address.

The engine is llama.cpp's ``llama-server`` with a recogniser in GGUF form, each
file pinned by size and SHA-256. It is pinned for an Apple-silicon Mac only; any
other machine gives ``parse`` the address of an engine.
"""
