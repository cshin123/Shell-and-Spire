def test_full_play_through():
    """Drives the real game headlessly: title -> new game -> NPCs -> quest -> battles ->
    obstacle -> menus -> gate -> boss."""
    from tests.driver import play_through

    d = play_through()
    st = d.app.state
    assert st.has("chapter1_complete")
    assert sum(c.attempts for c in st.cards.values()) > 5
