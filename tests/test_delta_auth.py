import hashlib
import hmac

from exit_manager.delta.auth import auth_headers, build_query, prehash, sign


def test_prehash_matches_the_docs_example():
    assert (
        prehash("GET", "1542110948", "/v2/orders", "?product_id=1&state=open")
        == "GET1542110948/v2/orders?product_id=1&state=open"
    )


def test_query_is_sorted_and_drops_nulls():
    assert build_query({"state": "open", "product_id": 1, "unused": None}) == "?product_id=1&state=open"
    assert build_query(None) == ""


def test_signature_is_hmac_sha256_over_the_prehash():
    expected = hmac.new(
        b"secret", b"GET1542110948/v2/orders?product_id=1&state=open", hashlib.sha256
    ).hexdigest()
    assert sign("secret", "GET", "1542110948", "/v2/orders", "?product_id=1&state=open") == expected


def test_body_is_part_of_the_signature():
    a = sign("secret", "POST", "1700000000", "/v2/orders", "", '{"size":1}')
    b = sign("secret", "POST", "1700000000", "/v2/orders", "", '{"size":2}')
    assert a != b and len(a) == 64


def test_signed_post_headers_include_content_type():
    h = auth_headers("key", "secret", "POST", "/v2/orders", "", '{"size":1}', timestamp=1700000000)
    assert h["api-key"] == "key" and h["timestamp"] == "1700000000"
    assert h["Content-Type"] == "application/json" and h["User-Agent"]
    assert len(h["signature"]) == 64


def test_get_headers_have_no_content_type():
    h = auth_headers("key", "secret", "GET", "/v2/positions", "?product_id=3", timestamp=1700000000)
    assert "Content-Type" not in h
