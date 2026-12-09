from product_query_agent.core.security import UserContext, current_user, get_current_user


def test_admin_can_access_everything():
    assert UserContext(user_id="a", role="admin").can_access("任何产品")


def test_user_access_depends_on_allowed_prefixes():
    user = UserContext(user_id="u", allowed_prefixes=["MacBook", "iPad"])
    assert user.can_access("MacBook Pro")
    assert not user.can_access("iPhone 15")


def test_user_without_prefixes_has_no_access():
    assert not UserContext(user_id="u").can_access("MacBook Pro")


def test_get_current_user_defaults_to_anonymous():
    token = current_user.set(None)
    try:
        assert get_current_user().user_id == "anonymous"
    finally:
        current_user.reset(token)
