import trafilatura


def extract_article(url: str) -> dict:
    """
    Fetch a URL and extract clean article text using trafilatura.
    Falls back to newspaper4k if trafilatura fails.

    Returns dict with keys: title, author, text, extraction_method
    """
    result = {
        "title": "",
        "author": "",
        "text": "",
        "extraction_method": None,
    }

    # Try trafilatura first (highest accuracy)
    downloaded = trafilatura.fetch_url(url)
    if downloaded:
        metadata = trafilatura.extract(
            downloaded,
            include_links=False,
            include_images=False,
            output_format="txt",
            with_metadata=False,
        )
        meta = trafilatura.extract(
            downloaded,
            output_format="json",
            include_links=False,
        )
        if metadata:
            result["text"] = metadata
            result["extraction_method"] = "trafilatura"
            if meta:
                import json
                try:
                    meta_dict = json.loads(meta)
                    result["title"] = meta_dict.get("title", "")
                    result["author"] = meta_dict.get("author", "")
                except json.JSONDecodeError:
                    pass
            return result

    # Fallback to newspaper4k
    try:
        from newspaper import Article
        article = Article(url)
        article.download()
        article.parse()
        result["title"] = article.title or ""
        result["author"] = ", ".join(article.authors) if article.authors else ""
        result["text"] = article.text or ""
        result["extraction_method"] = "newspaper4k"
        return result
    except Exception:
        pass

    result["text"] = f"[Could not extract article content from {url}]"
    result["extraction_method"] = "failed"
    return result
