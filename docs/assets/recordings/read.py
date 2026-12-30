from langchain_avikala import AvikalaLoader

for piece in AvikalaLoader("my.pdf").load():
    print("--- page", piece.metadata["page"], "---")
    print(piece.page_content)
    if "remarks" in piece.metadata:
        print("Not read, or in doubt:", piece.metadata["remarks"])
