from app.core.config import allowed_schema


def test_local_and_customer_test_schemas_are_explicitly_supported():
    assert allowed_schema("linlin_dev")
    assert allowed_schema("linlin_test_a1b2")
    assert allowed_schema("yunying_uat")


def test_unscoped_or_unapproved_schema_is_rejected():
    assert not allowed_schema("public")
    assert not allowed_schema("yunying")
    assert not allowed_schema("linlin")
