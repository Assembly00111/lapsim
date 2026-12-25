"""About screen, and moving around the site."""

import pytest


def test_about_looks_right(sized_site):
    page = sized_site.open("about")
    assert page.locator("#warning").is_hidden()  # no results here
    sized_site.shot("about")
    sized_site.check()


def test_every_link_inside_the_site_opens_a_screen(site):
    page = site.open("about")
    links = page.eval_on_selector_all("#screen-about a[href^='#']", "links => links.map(link => link.getAttribute('href'))")
    assert set(links) == {"#lap", "#setup", "#tracks", "#compare", "#sensitivity"}
    for link in links:
        page.click(f"#screen-about a[href='{link}']")
        page.wait_for_selector(f"#screen-{link[1:]}")
        assert page.title().lower().startswith(link[1:])
        assert page.locator("nav a[aria-current=page]").count() == 1
        page.go_back()
        page.wait_for_selector("#screen-about")
    page.click("#nav-setup")
    page.click("#screen-setup a[href='#about']")
    page.wait_for_selector("#screen-about")
    site.check()


@pytest.mark.parametrize("width", [320, 360, 820])
def test_no_sideways_scrolling_at_other_widths(open_site, width):
    site = open_site((width, 740))
    for screen in ("setup", "tracks", "lap", "compare", "sensitivity", "about"):
        site.open() if screen == "setup" else site.go(screen)
        if screen in ("lap", "compare"):
            site.settled(screen)
        site.check()
        # The tabs themselves must fit too.
        assert site.page.evaluate("nav.scrollWidth <= nav.clientWidth"), screen
