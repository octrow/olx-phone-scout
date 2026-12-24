from src.analysis.analyzer import AndroidAnalyzer
from src.analysis.market_data import MARKET_PRICES
from src.detection.patterns import detect_phone_brand, strip_exchange_wish


def test_wanted_phone_in_exchange_is_ignored():
    assert detect_phone_brand("Oppo Reno7 4G 128 GB (обмен на iphone 13 pro)")[0] == "oppo"
    assert detect_phone_brand("Poco X5 айырбас на iphone 11")[0] == "poco"


def test_phone_being_sold_is_kept():
    assert "Iphone 12 pro" in strip_exchange_wish("Обмен Iphone 12 pro 6/256gb на что то")
    assert strip_exchange_wish("iPhone 13 128gb") == "iPhone 13 128gb"


def test_variants_get_their_own_market_price_not_the_base_models():

    analyzer = AndroidAnalyzer.__new__(AndroidAnalyzer)
    analyzer.market_prices = MARKET_PRICES
    assert analyzer.get_market_price_info("xiaomi 13 lite 256gb") is None  # not the flagship 13
    assert analyzer.get_market_price_info("samsung s20 plus") is MARKET_PRICES["samsung s20+"]
    assert analyzer.get_market_price_info("iphone 11 pro 256") is MARKET_PRICES["iphone 11 pro"]
    assert analyzer.get_market_price_info("xiaomi 13 256gb") is MARKET_PRICES["xiaomi 13"]


def test_iphone_x_family_and_samsung_s_are_not_confused():

    analyzer = AndroidAnalyzer.__new__(AndroidAnalyzer)
    assert analyzer.extract_model_from_title("iPhone XR 64") == "iphone xr"
    assert analyzer.extract_model_from_title("iPhone XS Max 256") == "iphone xs max"
    assert analyzer.extract_model_from_title("iPhone XS 64") == "iphone xs"  # not "samsung s64"
    assert analyzer.extract_model_from_title("iPhone X 64gb") == "iphone x"


def test_samsung_a_series_needs_word_boundary_and_no_other_brand():
    analyzer = AndroidAnalyzer.__new__(AndroidAnalyzer)
    for title in ("Oppo A52 128gb", "Realme A5 64", "Оппо А52", "Tecno Spark a52"):
        assert analyzer.extract_model_from_title(title) is None, title
    assert analyzer.extract_model_from_title("Samsung Galaxy A52") == "samsung a52"
    assert analyzer.extract_model_from_title("Самсунг А52") == "samsung a52"
    assert analyzer.extract_model_from_title("A52 128gb") == "samsung a52"
    assert analyzer.extract_model_from_title("Galaxy A 52") == "samsung a52"


def test_samsung_a_series_keeps_model_when_brand_is_glued_or_title_has_other_words():
    analyzer = AndroidAnalyzer.__new__(AndroidAnalyzer)
    cases = {
        "SamsungA32 128 gb": "samsung a32",
        "Продам телефон СамсунгА52": "samsung a52",
        "Самсунг галаксиА50": "samsung a50",
        "Самсунг а52 128г Хуавей часы 46д": "samsung a52",
        "Samsung A52 сатылады ауыстыру айфонға": "samsung a52",
        "Samsung Galaxy A54 (не Xiaomi)": "samsung a54",
        "samsung\na52": "samsung a52",
        "Samsung A51, Redmi 9": "samsung a51",
        "А52 пользовался полгода": "samsung a52",
        "А52 попользовался немного": "samsung a52",
        "А52 спокойно торг": "samsung a52",
        "А52 донор на запчасти": "samsung a52",
        "А52 6/128 мотор вибро работает": "samsung a52",
        "А52 гугл аккаунт отвязан": "samsung a52",
        "А52 12+256": "samsung a52",
    }
    for title, model in cases.items():
        assert analyzer.extract_model_from_title(title) == model, title


def test_other_brand_a_series_is_not_samsung():
    analyzer = AndroidAnalyzer.__new__(AndroidAnalyzer)
    for title in (
        "Редми А3 продается срочно",
        "Орро А78 256ГБ",
        "Оппа А18",
        "ZTЕ blade A36",
        "Продам телефон ксиаоми ми а 8",
        "Продам inoi A22 Lite",
        "Blackview A55",
        "Doogee A50",
        "oppo\na52",
        "OppoA52",
        "OPPA A17K",
        "Opppo A12",
        "Opp A5s",
        "Смартфон Redme A5",
        "Продам сотку Редьми А 3 х",
        "Телефон ретро сименс А55",
        "Ericsson A1018s",
    ):
        assert analyzer.extract_model_from_title(title) is None, title


def test_cyrillic_preposition_s_is_not_samsung_s_series():
    analyzer = AndroidAnalyzer.__new__(AndroidAnalyzer)
    cases = {
        "Redmi Note 12 с 128gb": "redmi note 12",
        "Xiaomi 13 с 8/256": "xiaomi 13",
        "Samsung S23 с 256gb": "samsung s23",
        "Galaxy S23 с 128": "samsung s23",
        "Samsung S21 FE с 128": "samsung s21 fe",
        "Самсунг с 24": "samsung s24",
        "самсунг с24 ультра": "samsung s24 ultra",
        "Самсунг Галакси с 23": "samsung s23",
        "S22 128gb": "samsung s22",
    }
    for title, model in cases.items():
        assert analyzer.extract_model_from_title(title) == model, title


def test_pixel_a_suffix_must_stand_alone():
    analyzer = AndroidAnalyzer.__new__(AndroidAnalyzer)
    cases = {
        "Google Pixel 8 Almaty 128gb": "pixel 8",
        "Pixel 7 android": "pixel 7",
        "Pixel 8a": "pixel 8a",
        "Google Pixel 7a 128gb": "pixel 7a",
        "Pixel 8 Pro": "pixel 8 pro",
    }
    for title, model in cases.items():
        assert analyzer.extract_model_from_title(title) == model, title


def test_samsung_galaxy_note_is_not_redmi_note():
    analyzer = AndroidAnalyzer.__new__(AndroidAnalyzer)
    analyzer.market_prices = MARKET_PRICES
    for title in (
        "Samsung Galaxy Note 20 Ultra",
        "Galaxy Note 10 Plus",
        "Samsung Note 9 128gb",
        "Самсунг Галакси Ноте 20",
        "Samsung Galaxy Note 10 Pro",
    ):
        assert analyzer.extract_model_from_title(title) is None, title
    assert analyzer.get_market_price_info("samsung galaxy note 10 pro") is None
    cases = {
        "Note 12 Pro 256gb": "redmi note 12 pro",
        "Нот 13": "redmi note 13",
        "Ноте 11 Pro": "redmi note 11 pro",
    }
    for title, model in cases.items():
        assert analyzer.extract_model_from_title(title) == model, title
