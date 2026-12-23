import datetime
import re

from playwright.sync_api import expect

from .conftest import AXE, PASSWORD, new_name

TODAY = datetime.date.today()
DAY = datetime.timedelta(days=1)


def make_list(page, name):
    page.fill("[name=name]", name)
    page.keyboard.press("Enter")
    expect(page.locator("#list-name")).to_have_text(name)


def add_item(page, text, due=None):
    page.fill("[name=text]", text)
    if due:
        page.fill("[name=due_date]", due.isoformat())
    page.keyboard.press("Enter")
    expect(page.locator("#items")).to_contain_text(text)


def texts(page):
    return page.locator("#items li.item .content label").all_inner_texts()


def drag(page, source, target, below=False):
    a = page.locator("#items li.item", has_text=source).locator(".grip").bounding_box()
    b = page.locator("#items li.item", has_text=target).bounding_box()
    page.mouse.move(a["x"] + a["width"] / 2, a["y"] + a["height"] / 2)
    page.mouse.down()
    page.mouse.move(a["x"] + 5, a["y"] + 10, steps=3)
    page.mouse.move(b["x"] + 30, b["y"] + b["height"] * (0.8 if below else 0.2), steps=12)
    page.mouse.up()
    page.wait_for_timeout(500)


def active(page, attribute="id"):
    """A property (id, name, type...) or attribute (aria-label) of the focused element."""
    return page.evaluate("(a) => { const e = document.activeElement; return e && (e[a] ?? e.getAttribute(a)); }", attribute)


# ---------------------------------------------------------------- the core app

def test_accounts_lists_and_items(base_url, make_page, signup):
    page = make_page()
    page.goto(base_url + "/")
    expect(page).to_have_url(base_url + "/login")  # signed out: sent to the login page
    page.click("#submit")
    expect(page.locator("#error")).to_contain_text("Enter your email or username")
    page.fill("#identifier", "nobody_here")
    page.fill("#password", "wrongpassword")
    page.click("#submit")
    expect(page.locator("#error")).to_contain_text("Wrong email/username or password")

    name = signup(page)
    make_list(page, "Groceries")
    for text in ("Rice", "Eggs", "<img src=x onerror=alert(1)>"):  # the last one must stay plain text
        add_item(page, text)
    page.get_by_label("Eggs", exact=True).check()
    expect(page.locator("#count")).to_have_text("2 open items")
    expect(page.locator("#items li.done")).to_contain_text("Eggs")
    page.reload()  # session and data survive a refresh
    expect(page.locator("#items li.done")).to_contain_text("Eggs")

    page.click("[aria-label='Edit Rice']")
    page.fill("#dialog-input", "Brown rice")
    page.keyboard.press("Enter")
    expect(page.locator("#items")).to_contain_text("Brown rice")
    page.click("[aria-label='Delete Brown rice']")
    expect(page.locator("#items")).not_to_contain_text("Brown rice")
    page.click("#rename")
    page.fill("#dialog-input", "Market")
    page.click("#dialog-ok")
    expect(page.locator("#list-name")).to_have_text("Market")
    page.click("#delete-list")
    page.get_by_role("button", name="Cancel").click()  # deleting asks first
    expect(page.locator("#list-name")).to_have_text("Market")

    page.click("#logout")
    expect(page).to_have_url(base_url + "/login")
    page.goto(base_url + "/")
    expect(page).to_have_url(base_url + "/login")
    page.fill("#identifier", name)
    page.fill("#password", PASSWORD)
    page.click("#submit")
    page.get_by_role("link", name=re.compile("Market")).click()  # same data after logging in again
    expect(page.locator("#items")).to_contain_text("<img src=x onerror=alert(1)>")
    assert page.script_errors == []


def test_phone_layout_has_no_sideways_scroll(base_url, make_page, signup):
    page = make_page(375, 740)
    signup(page)
    make_list(page, "Phone list")
    add_item(page, "A fairly long item name that has to wrap on a narrow screen", TODAY - DAY)
    assert page.evaluate("document.documentElement.scrollWidth <= 375")
    page.click(".back")
    expect(page.locator("#lists")).to_be_visible()


# ---------------------------------------------------- due dates, filters, ordering

def test_due_dates_filters_and_clear_completed(base_url, make_page, signup):
    page = make_page()
    signup(page)
    make_list(page, "Chores")
    add_item(page, "Late", TODAY - 2 * DAY)
    add_item(page, "Now", TODAY)
    add_item(page, "Soon", TODAY + 5 * DAY)
    add_item(page, "Whenever")
    late = page.locator("li.item", has_text="Late")
    expect(late).to_have_class(re.compile("overdue"))
    expect(late.locator(".due")).to_contain_text("Overdue")
    expect(page.locator("li.item", has_text="Now").locator(".due")).to_have_text("Due today")
    expect(page.locator("li.item", has_text="Now")).not_to_have_class(re.compile("overdue"))
    page.get_by_label("Late", exact=True).check()  # done items are not overdue
    expect(late).not_to_have_class(re.compile("overdue"))
    page.click("[aria-label='Edit Soon']")  # set, then remove, a due date
    page.fill("#dialog-date", (TODAY - DAY).isoformat())
    page.click("#dialog-ok")
    expect(page.locator("li.item", has_text="Soon")).to_have_class(re.compile("overdue"))
    page.click("[aria-label='Edit Soon']")
    page.click("#dialog-date-clear")
    page.click("#dialog-ok")
    expect(page.locator("li.item", has_text="Soon").locator(".due")).to_have_count(0)

    page.get_by_label("Whenever", exact=True).check()
    expect(page.locator("li.item.done")).to_have_count(2)
    page.click("[data-filter=open]")
    assert texts(page) == ["Now", "Soon"]
    expect(page.locator("[data-filter=open]")).to_have_attribute("aria-pressed", "true")
    page.click("[data-filter=done]")
    assert texts(page) == ["Late", "Whenever"]
    page.click("[data-filter=all]")
    expect(page.locator("#clear-done")).to_have_text("Clear completed (2)")
    page.click("#clear-done")
    page.get_by_role("button", name="Cancel").click()
    assert len(texts(page)) == 4
    page.click("#clear-done")
    page.click("#dialog-ok")
    expect(page.locator("#clear-done")).to_be_disabled()
    assert texts(page) == ["Now", "Soon"]


def test_reordering_by_mouse_keyboard_and_touch(base_url, make_page, signup):
    page = make_page()
    signup(page)
    make_list(page, "Order")
    for text in ("Alpha", "Bravo", "Charlie", "Delta"):
        add_item(page, text)
    drag(page, "Delta", "Alpha")
    assert texts(page) == ["Delta", "Alpha", "Bravo", "Charlie"]
    page.reload()
    expect(page.locator("#items li.item").first).to_be_visible()
    assert texts(page) == ["Delta", "Alpha", "Bravo", "Charlie"]  # saved on the server

    # keyboard: focus the handle, then Up / Down / Home / End
    page.get_by_role("button", name="Reorder Charlie").focus()
    page.keyboard.press("ArrowUp")
    assert texts(page) == ["Delta", "Alpha", "Charlie", "Bravo"]
    assert active(page, "aria-label") == "Reorder Charlie"  # focus stays on the moved item
    expect(page.locator("#status")).to_have_text("Charlie moved to position 3 of 4.")
    page.keyboard.press("Home")
    page.keyboard.press("Home")
    expect(page.locator("#status")).to_have_text("Already first.")
    page.keyboard.press("End")
    assert texts(page) == ["Delta", "Alpha", "Bravo", "Charlie"]
    page.reload()
    expect(page.locator("#items li.item").first).to_be_visible()
    assert texts(page) == ["Delta", "Alpha", "Bravo", "Charlie"]

    # in a filtered view only the visible items swap places
    page.get_by_label("Alpha", exact=True).check()
    page.click("[data-filter=open]")
    assert texts(page) == ["Delta", "Bravo", "Charlie"]
    page.get_by_role("button", name="Reorder Charlie").focus()
    page.keyboard.press("Home")
    page.click("[data-filter=all]")
    assert texts(page) == ["Charlie", "Alpha", "Delta", "Bravo"]


def test_touch_drag_on_a_phone(base_url, make_page, signup):
    page = make_page(375, 740, has_touch=True, is_mobile=True)
    signup(page)
    make_list(page, "Touch")
    for text in ("One", "Two", "Three"):
        add_item(page, text)
    cdp = page.context.new_cdp_session(page)
    grip = page.locator("li.item", has_text="One").locator(".grip").bounding_box()
    target = page.locator("li.item", has_text="Three").bounding_box()
    x, y = grip["x"] + grip["width"] / 2, grip["y"] + grip["height"] / 2

    def touch(kind, px=0, py=0):
        cdp.send("Input.dispatchTouchEvent", {"type": kind, "touchPoints": [{"x": px, "y": py}] if kind != "touchEnd" else []})

    touch("touchStart", x, y)
    for step in range(1, 13):
        touch("touchMove", x + 2, y + (target["y"] + target["height"] - 4 - y) * step / 12)
    touch("touchEnd")
    page.wait_for_timeout(600)
    assert texts(page) == ["Two", "Three", "One"]


# ------------------------------------------------------------------- sharing

def test_sharing_a_list_between_two_people(base_url, make_page, signup):
    owner_page, member_page = make_page(), make_page()
    owner = signup(owner_page)
    member = signup(member_page, new_name("friend").upper())  # names are not case sensitive
    make_list(owner_page, "Trip")
    add_item(owner_page, "Passport")

    owner_page.click("#share")
    dialog = owner_page.locator("#share-dialog")
    expect(dialog).to_be_visible()
    owner_page.fill("#share-input", "no_such_person")
    owner_page.keyboard.press("Enter")
    expect(owner_page.locator("#share-error")).to_contain_text("No account with that email or username")
    owner_page.fill("#share-input", owner)
    owner_page.keyboard.press("Enter")
    expect(owner_page.locator("#share-error")).to_contain_text("your own list")
    owner_page.fill("#share-input", member)
    owner_page.keyboard.press("Enter")
    expect(owner_page.locator("#people")).to_contain_text(member)
    owner_page.fill("#share-input", member)
    owner_page.keyboard.press("Enter")
    expect(owner_page.locator("#share-error")).to_contain_text("already shared")
    owner_page.keyboard.press("Escape")  # the dialog closes from the keyboard
    expect(dialog).not_to_be_visible()
    expect(owner_page.locator("#role-note")).to_have_text("Shared with 1 person.")

    # the other person sees it under "Shared with you" and can work on the items
    member_page.reload()
    expect(member_page.locator("#shared-section")).to_be_visible()
    member_page.get_by_role("link", name=re.compile("Trip")).click()
    expect(member_page.locator("#items")).to_contain_text("Passport")
    expect(member_page.locator("#role-note")).to_contain_text(f"Shared with you by {owner}")
    for hidden in ("#share", "#rename", "#delete-list"):
        expect(member_page.locator(hidden)).to_be_hidden()
    expect(member_page.locator("#leave")).to_be_visible()
    add_item(member_page, "Tickets")
    member_page.get_by_label("Passport", exact=True).check()
    owner_page.reload()  # ...and the owner sees those changes
    expect(owner_page.locator("#items")).to_contain_text("Tickets")
    expect(owner_page.locator("li.item.done")).to_contain_text("Passport")
    expect(owner_page.get_by_role("link", name=re.compile("Trip"))).to_contain_text("Shared with 1")

    # the owner stops sharing; the access ends
    owner_page.click("#share")
    owner_page.get_by_role("button", name=f"Stop sharing with {member}").click()
    expect(owner_page.locator("#people")).not_to_contain_text(member)
    owner_page.keyboard.press("Escape")
    member_page.reload()
    expect(member_page.locator("#shared-section")).to_be_hidden()
    expect(member_page.locator("#no-lists")).to_be_visible()


def test_a_member_can_leave_and_a_stranger_sees_nothing(base_url, make_page, signup):
    owner_page, member_page, stranger_page = make_page(), make_page(), make_page()
    signup(owner_page)
    member = signup(member_page)
    signup(stranger_page)
    make_list(owner_page, "Private")
    owner_page.click("#share")
    owner_page.fill("#share-input", member)
    owner_page.keyboard.press("Enter")
    expect(owner_page.locator("#people")).to_contain_text(member)
    list_url = owner_page.url
    member_page.goto(list_url)
    expect(member_page.locator("#list-name")).to_have_text("Private")
    stranger_page.goto(list_url)  # the address of someone else's list shows nothing
    expect(stranger_page.locator("#list-name")).to_be_hidden()
    expect(stranger_page.locator("#pick")).to_be_visible()
    member_page.click("#leave")
    member_page.click("#dialog-ok")
    expect(member_page.locator("#shared-section")).to_be_hidden()


# --------------------------------------------------- keyboard and screen readers

def test_keyboard_only_use_and_labels(base_url, make_page, signup):
    page = make_page()
    signup(page)
    page.goto(base_url + "/")
    page.keyboard.press("Tab")
    assert active(page, "className") == "skip"  # first stop: skip link
    page.keyboard.press("Enter")
    assert active(page) == "main"
    assert page.url.endswith("/")  # the address did not change, so an open list stays open

    page.locator("[name=name]").focus()
    page.keyboard.type("Keys")
    page.keyboard.press("Enter")  # creating a list puts the keyboard in "Add an item"
    expect(page.locator("#list-name")).to_have_text("Keys")
    assert active(page, "name") == "text"
    for text in ("Buy milk", "Walk dog", "Call mum"):
        page.keyboard.type(text)
        page.keyboard.press("Enter")
        expect(page.locator("#items")).to_contain_text(text)
        assert active(page, "name") == "text"
    expect(page.locator("#status")).to_have_text("Call mum added.")

    # names that a screen reader announces
    assert page.get_by_role("navigation", name="Lists").is_visible()
    assert page.get_by_role("main").is_visible()
    assert page.get_by_role("group", name="Show items").is_visible()
    assert page.get_by_role("checkbox", name="Buy milk").is_visible()
    for name in ("Edit Buy milk", "Delete Buy milk", "Reorder Buy milk"):
        assert page.get_by_role("button", name=name).is_visible(), name
    assert page.get_by_role("textbox", name="New item").is_visible()
    assert page.get_by_role("textbox", name="Due date (optional)").count() or page.get_by_label("Due date (optional)").count()
    expect(page.get_by_role("link", name=re.compile("Keys"))).to_have_attribute("aria-current", "page")
    expect(page.locator("#reorder-help")).to_be_visible()

    # ticking keeps the keyboard on the same checkbox and announces the change
    box = page.get_by_role("checkbox", name="Walk dog")
    box.focus()
    page.keyboard.press("Space")
    expect(box).to_be_checked()
    assert active(page) == "item-" + box.get_attribute("id").split("-")[1]
    expect(page.locator("#status")).to_have_text("Walk dog marked done.")

    # the edit dialog traps focus, closes with Escape and gives focus back
    edit = page.get_by_role("button", name="Edit Buy milk")
    edit.focus()
    page.keyboard.press("Enter")
    expect(page.locator("#dialog")).to_be_visible()
    assert active(page) == "dialog-input"
    page.keyboard.press("Escape")
    expect(page.locator("#dialog")).not_to_be_visible()
    assert active(page, "aria-label") == "Edit Buy milk"

    # deleting moves the keyboard to the next item
    page.get_by_role("button", name="Delete Buy milk").focus()
    page.keyboard.press("Enter")
    expect(page.locator("#items")).not_to_contain_text("Buy milk")
    assert active(page, "type") == "checkbox"
    expect(page.locator("#status")).to_have_text("Buy milk deleted.")


# ---------------------------------------------------------------------- dark mode

def rgb(page, selector="body"):
    return page.evaluate(f"getComputedStyle(document.querySelector('{selector}')).backgroundColor")


def test_dark_mode_follows_device_and_can_be_toggled(base_url, make_page, signup):
    dark = make_page(color_scheme="dark")
    dark.goto(base_url + "/login")
    assert rgb(dark) == "rgb(15, 20, 26)"  # follows the device setting
    expect(dark.locator("#theme")).to_have_text("Light mode")
    dark.click("#theme")
    assert rgb(dark) == "rgb(244, 246, 248)"
    dark.reload()
    assert rgb(dark) == "rgb(244, 246, 248)"  # the choice is remembered
    expect(dark.locator("html")).to_have_attribute("data-theme", "light")

    light = make_page(color_scheme="light")
    signup(light)
    assert rgb(light) == "rgb(244, 246, 248)"
    light.click("#theme")
    assert rgb(light) == "rgb(15, 20, 26)"
    light.reload()
    assert rgb(light) == "rgb(15, 20, 26)"
    expect(light.get_by_role("button", name="Switch to light mode")).to_be_visible()


# ------------------------------------------------------- automated accessibility scan

RULES = "{ runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa', 'best-practice'] } }"


def scan(page, where):
    page.add_script_tag(path=str(AXE))
    result = page.evaluate(f"axe.run(document, {RULES})")
    found = [f"{v['id']}: {v['help']} -> " + "; ".join(n['target'][0] if isinstance(n['target'][0], str) else str(n['target'][0]) for n in v['nodes'][:3])
             for v in result["violations"]]
    assert not found, f"{where}:\n" + "\n".join(found)


def test_no_accessibility_violations_in_light_and_dark(base_url, make_page, signup):
    for scheme in ("light", "dark"):
        page = make_page(color_scheme=scheme, bypass_csp=True)
        page.goto(base_url + "/login")
        scan(page, f"{scheme}: login")
        page.goto(base_url + "/signup")
        page.click("#submit")  # with an error showing
        scan(page, f"{scheme}: sign-up with error")

        signup(page)
        scan(page, f"{scheme}: no lists yet")
        make_list(page, "Scan list")
        add_item(page, "Overdue thing", TODAY - DAY)
        add_item(page, "Soon thing", TODAY + DAY)
        add_item(page, "Done thing")
        page.get_by_label("Done thing", exact=True).check()
        expect(page.locator("li.item.done")).to_have_count(1)
        scan(page, f"{scheme}: list with items")
        page.click("[data-filter=done]")
        scan(page, f"{scheme}: done filter")
        page.click("[data-filter=open]")
        page.click("[data-filter=all]")
        page.click("[aria-label='Edit Soon thing']")
        scan(page, f"{scheme}: edit dialog")
        page.keyboard.press("Escape")
        page.click("#share")
        page.fill("#share-input", "nobody_at_all")
        page.keyboard.press("Enter")
        expect(page.locator("#share-error")).to_be_visible()
        scan(page, f"{scheme}: share dialog with error")
        page.keyboard.press("Escape")
        page.click("#clear-done")
        scan(page, f"{scheme}: confirm dialog")
        page.keyboard.press("Escape")

        phone = make_page(375, 740, color_scheme=scheme, bypass_csp=True)
        signup(phone)
        make_list(phone, "Phone scan")
        add_item(phone, "Phone item", TODAY - DAY)
        scan(phone, f"{scheme}: phone list")
