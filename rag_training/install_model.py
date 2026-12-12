from .local_ai import BGE, MODELS, download


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Install a pinned CPU embedding model.")
    parser.add_argument("name", nargs="?", choices=MODELS, default=BGE)
    download(parser.parse_args().name)
