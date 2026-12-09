"""Tests for including reservationFriendlyNames in Apprise notifications."""

from datetime import date, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch

import CheckRoyalCaribbeanPrice as c
from apprise import NotifyFormat


def _make_account() -> c.AccountInfo:
    account = c.AccountInfo(username="test_user@example.invalid", password="password", cruise_line="royal")
    account.access = MagicMock()
    account.access.token = "fake_token"
    account.access.id = "fake_id"
    account.access.loyalty_number = None
    return account


def _make_checkout_url(sail_days_out: int = 400) -> str:
    sail = (date.today() + timedelta(days=sail_days_out)).isoformat()
    return (
        f"https://www.royalcaribbean.com/checkout/guest-info?sailDate={sail}"
        "&shipCode=WN&packageCode=WN07X123&selectedCurrencyCode=USD&country=USA"
        "&cabinClassType=BALCONY&roomIndex=0&r0a=2&r0c=0&r0b=n&r0r=n&r0s=n"
        "&r0q=n&r0t=n&r0d=BALCONY&r0D=y&r0e=N&r0f=4D&r0g=BESTRATE"
    )


def test_friendly_name_helpers_handle_string_int_none_and_mock():
    cfg = c.CruiseAppConfig(reservation_names={
        "1234567": "Summer Cruise",
        7654321: "  Winter Cruise  ",
        "9999999": "   ",
    })
    with patch("CheckRoyalCaribbeanPrice.config", cfg):
        assert c.reservation_friendly_name("1234567") == "Summer Cruise"
        assert c.reservation_friendly_name(1234567) == "Summer Cruise"
        assert c.reservation_friendly_name("7654321") == "Winter Cruise"
        assert c.reservation_friendly_name("9999999") is None
        assert c.reservation_friendly_name("0000000") is None
        assert c.reservation_friendly_name(None) is None

        assert c.format_reservation_label("1234567") == "Reservation #1234567 (Summer Cruise)"
        assert c.format_reservation_label("0000000") == "Reservation #0000000"
        assert c.format_reservation_label(None) == ""

        assert c.reservation_notification_title("Cruise Price Alert", "1234567") == (
            "Cruise Price Alert - Summer Cruise"
        )
        assert c.reservation_notification_title("Cruise Price Alert", "0000000") == "Cruise Price Alert"
        assert c.reservation_notification_title("Cruise Price Alert", None) == "Cruise Price Alert"

    # Default empty config and unconfigured MagicMock must preserve base titles cleanly.
    with patch("CheckRoyalCaribbeanPrice.config", c.CruiseAppConfig()):
        assert c.reservation_friendly_name("1234567") is None
        assert c.format_reservation_label("1234567") == "Reservation #1234567"
        assert c.reservation_notification_title("Cruise Price Alert", "1234567") == "Cruise Price Alert"

    with patch("CheckRoyalCaribbeanPrice.config", MagicMock()):
        assert c.reservation_friendly_name("1234567") is None
        assert c.reservation_notification_title("Cruise Price Alert", "1234567") == "Cruise Price Alert"


def test_cruise_price_alert_includes_friendly_name_for_booked_only():
    apobj = MagicMock()
    cfg = c.CruiseAppConfig(
        apobj=apobj,
        date_display_format="%m/%d/%Y",
        reservation_names={"1234567": "Summer Cruise"},
    )
    ship_dictionary = MagicMock()
    ship_dictionary.get_ship.return_value = "Wonder of the Seas"
    results = {
        "room_available": True,
        "sailing_nights": 7,
        "available_rooms": [],
        "base_fare": {"fare": 2500.0, "gratuities": 100.0, "insurance": 50.0, "obc": 0.0},
    }

    with patch("CheckRoyalCaribbeanPrice.config", cfg), \
         patch("CheckRoyalCaribbeanPrice.history", MagicMock()), \
         patch("CheckRoyalCaribbeanPrice.log", Mock()), \
         patch("CheckRoyalCaribbeanPrice.get_room_price_via_API", return_value=results):
        c.get_cruise_price(
            _make_account(),
            {"bookingId": "1234567", "url": _make_checkout_url()},
            ship_dictionary,
            automatic_URL=True,
            paid_price_struct={"paidPrice": 3000.0},
        )
        assert apobj.notify.call_count == 1
        kwargs = apobj.notify.call_args.kwargs
        assert kwargs["title"] == "Cruise Price Alert - Summer Cruise"
        assert kwargs["body"].startswith("Reservation #1234567 (Summer Cruise)\nRebook!")
        assert kwargs["body_format"] == NotifyFormat.TEXT

        # Prospective watchlist URL (no bookingId) keeps the default title and body.
        apobj.notify.reset_mock()
        c.get_cruise_price(
            _make_account(),
            {"url": _make_checkout_url()},
            ship_dictionary,
            automatic_URL=False,
            paid_price_struct={"paidPrice": 3000.0},
        )
        assert apobj.notify.call_count == 1
        watch_kwargs = apobj.notify.call_args.kwargs
        assert watch_kwargs["title"] == "Cruise Price Alert"
        assert watch_kwargs["body"].startswith("Consider Booking!")


def test_upgrade_alert_includes_friendly_name():
    apobj = MagicMock()
    cfg = c.CruiseAppConfig(
        apobj=apobj,
        check_for_upgrades=True,
        upgrade_alert_below=200.0,
        upgrade_sister_categories=False,
        reservation_names={"1234567": "Summer Cruise"},
    )
    url_params = SimpleNamespace(
        is_royal=True,
        currency_code="USD",
        cabin_class_string="BALCONY",
        stateroom_subtype="D",
        stateroom_category_code="4D",
        all_included=False,
        refundable=False,
        prepaid_grats=False,
        travel_insurance=False,
        number_of_adults=2,
        number_of_children=0,
        coupon_code=None,
    )
    results = {
        "upgrade_rows": [
            {
                "type": "BALCONY",
                "subtype": "D",
                "category": "4D",
                "display_name": "Ocean View Balcony",
                "name": "Ocean View Balcony",
                "price": 1700.0,
                "rooms_left": 5,
                "guarantee": False,
                "connecting": False,
                "refundability": None,
            },
            {
                "type": "DELUXE",
                "subtype": "GS",
                "category": "GS",
                "display_name": "Grand Suite",
                "name": "Grand Suite",
                "price": 1800.0,
                "rooms_left": 2,
                "guarantee": False,
                "connecting": False,
                "refundability": None,
            },
        ],
        "base_fare": {"fare": 1700.0},
    }
    paid_struct = {"paid_price": 1700.0, "fareAndTaxes": 1700.0, "isCasino": False}

    with patch("CheckRoyalCaribbeanPrice.config", cfg), \
         patch("CheckRoyalCaribbeanPrice.log", Mock()):
        c._report_upgrades(
            url_params,
            results,
            paid_struct,
            "08/19/2099 Wonder of the Seas Balcony 4D",
            "1234567",
            apobj,
        )

    assert apobj.notify.call_count == 1
    kwargs = apobj.notify.call_args.kwargs
    assert kwargs["title"] == "Cruise Upgrade Opportunity - Summer Cruise"
    assert "#1234567 (Summer Cruise)" in kwargs["body"]


def test_addon_alert_includes_friendly_name():
    apobj = MagicMock()
    cfg = c.CruiseAppConfig(
        reservation_names={"1234567": "Summer Cruise"},
    )
    booking = {"bookingId": "1234567", "shipCode": "WN", "sailDate": "20990819", "numberOfNights": 7}
    mock_resp = MagicMock()
    mock_resp.json.return_value = {
        "payload": {
            "title": "Deluxe Beverage Package",
            "startingFromPrice": {"adultPromotionalPrice": 40.0},
        }
    }
    ctx = c.WatchItemContext(
        prefix="pt_beverage",
        product="3005",
        passenger_ID="PAX1",
        passenger_name="Alex",
        room="6543",
        paid_price=50.0,
        guest_age_string="adult",
        sales_unit=None,
        for_watch=False,
        owner=True,
        reservations=[],
    )

    with patch("CheckRoyalCaribbeanPrice.config", cfg), \
         patch("CheckRoyalCaribbeanPrice.history", MagicMock()), \
         patch("CheckRoyalCaribbeanPrice.log", Mock()), \
         patch("CheckRoyalCaribbeanPrice._execute_api_request", return_value=mock_resp):
        c.get_new_order_price(_make_account(), booking, apobj, ctx)

    assert apobj.notify.call_count == 1
    kwargs = apobj.notify.call_args.kwargs
    assert kwargs["title"] == "Cruise Addon Price Alert - Summer Cruise"
    assert kwargs["body"].startswith("Reservation #1234567 (Summer Cruise)\nAlex: Rebook!")


def test_availability_alert_includes_friendly_name_and_validates_title(tmp_path):
    import apprise as apprise_mod

    notifier = apprise_mod.Apprise()
    assert notifier.add("mailto://user:password@example.invalid?format=html")
    service = next(iter(notifier))
    service.send = Mock(return_value=True)

    cfg = c.CruiseAppConfig(
        apobj=notifier,
        date_display_format="%m/%d/%Y",
        reservation_names={"1234567": "Summer Cruise"},
    )
    account = _make_account()
    booking = {
        "bookingId": "1234567",
        "passengerId": "PAX1",
        "shipCode": "WN",
        "shipName": "Wonder of the Seas",
        "sailDate": "20990819",
        "numberOfNights": 7,
        "passengersInStateroom": [{"passengerId": "PAX1"}],
    }
    category = c.AvailabilityCategory("show", ("SHOW1",))
    reservation = c.AvailabilityReservation("1234567", (category,))
    settings = c.AvailabilitySettings((reservation,), False, str(tmp_path / "state.json"))
    results = [c.AvailabilityResult("SHOW1", "Ice Spectacular", "available", "inventory", ("2099-08-20T20:00:00",))]

    with patch("CheckRoyalCaribbeanPrice.config", cfg), \
         patch("CheckRoyalCaribbeanPrice.log", Mock()), \
         patch("CheckRoyalCaribbeanPrice.log_warn", Mock()):
        msg = c.availability_message(booking, category, results)
        assert "Shows: Wonder of the Seas sailing 2099-08-19" in msg
        assert "Reservation #1234567 (Summer Cruise)" in msg
        assert c.deliver_availability(settings, account, booking, category, False, results)

    service.send.assert_called_once()
    send_kwargs = service.send.call_args.kwargs
    assert send_kwargs["title"] == "Cruise Reservation Availability - Summer Cruise"
    normalized_html = send_kwargs["body"].replace("&nbsp;", " ")
    assert "Shows: Wonder of the Seas sailing 2099-08-19" in normalized_html
    assert "Reservation #1234567 (Summer Cruise)" in normalized_html
