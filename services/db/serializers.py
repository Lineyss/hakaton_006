def found_to_dict(fp) -> dict:
    attrs = fp.attributes or {}
    task = fp.task
    source = fp.source

    matched_master = None
    if fp.matches:
        matched_master = {
            "name": fp.matches[0].master_product.name,
            "score": float(fp.matches[0].match_score) if fp.matches[0].match_score else None,
        }

    return {
        "id": fp.id,
        "name": fp.name,
        "price": float(fp.current_price) if fp.current_price else None,
        "old_price": float(fp.price_before_discount) if fp.price_before_discount else None,
        "source_code": source.code if source else None,
        "source_name": source.name if source else None,
        "category": attrs.get("category"),
        "attributes": attrs,
        "matched_master": matched_master,
        "collected_at": task.created_at.isoformat() if task else None,
    }


def master_to_dict(mp) -> dict:
    attrs = mp.attributes or {}

    latest_found = None
    if mp.matches:
        for m in mp.matches:
            if m.found_product and (latest_found is None or m.found_product.task.created_at > latest_found.task.created_at):
                latest_found = m.found_product

    return {
        "id": mp.id,
        "name": mp.name,
        "brand": mp.brand,
        "model": mp.model,
        "price": float(latest_found.current_price) if latest_found and latest_found.current_price else None,
        "old_price": float(latest_found.price_before_discount) if latest_found and latest_found.price_before_discount else None,
        "category": attrs.get("category"),
        "attributes": attrs,
        "collected_at": latest_found.task.created_at.isoformat() if latest_found and latest_found.task else None,
    }
