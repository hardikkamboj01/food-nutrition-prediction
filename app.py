import os
import re
import requests
import streamlit as st
import matplotlib.pyplot as plt
from dotenv import load_dotenv

# ---------------------------------------------------------
# Configuration
# ---------------------------------------------------------
load_dotenv()

# You can either:
# 1. Put USDA_API_KEY in a .env file, OR
# 2. Enter the key in the sidebar.
USDA_API_KEY = os.getenv("USDA_API_KEY", "DEMO_KEY")


# ---------------------------------------------------------
# USDA FoodData Central
# ---------------------------------------------------------
def search_food(food_query):
    """Search USDA FoodData Central and return the best match."""
    url = "https://api.nal.usda.gov/fdc/v1/foods/search"

    params = {
        "api_key": USDA_API_KEY,
        "query": food_query,
        "pageSize": 5,
    }

    response = requests.get(url, params=params, timeout=20)

    if response.status_code != 200:
        raise RuntimeError(
            f"USDA API error {response.status_code}: {response.text}"
        )

    data = response.json()

    foods = data.get("foods", [])
    if not foods:
        return None

    return foods[0]


def get_food_details(fdc_id, api_key):
    """Get complete USDA food information using its FDC ID."""
    url = f"https://api.nal.usda.gov/fdc/v1/food/{fdc_id}"

    response = requests.get(
        url,
        params={"api_key": api_key},
        timeout=20,
    )

    if response.status_code != 200:
        raise RuntimeError(
            f"USDA API error {response.status_code}: {response.text}"
        )

    return response.json()


def get_nutrients(food):
    """
    Extract calories, protein, carbohydrates and fat.
    USDA values are normally expressed per 100 g for database foods.
    """
    calories = 0.0
    protein = 0.0
    carbohydrates = 0.0
    fat = 0.0

    for item in food.get("foodNutrients", []):
        nutrient = item.get("nutrient", {})
        name = nutrient.get("name", "").lower()
        amount = item.get("amount")

        if amount is None:
            continue

        if name == "energy":
            unit = nutrient.get("unitName", "").upper()
            if unit == "KCAL":
                calories = float(amount)

        elif name == "protein":
            protein = float(amount)

        elif name == "carbohydrate, by difference":
            carbohydrates = float(amount)

        elif name == "total lipid (fat)":
            fat = float(amount)

    return calories, protein, carbohydrates, fat


# ---------------------------------------------------------
# Quantity handling
# ---------------------------------------------------------
def parse_food_input(text):
    """
    Supports examples such as:
      2 eggs
      3 bananas
      100 grams chicken breast
      250 g rice

    Returns:
      quantity, food_query, unit
    """
    text = text.strip()

    # Number at the beginning, e.g. "2 eggs" or "100g chicken"
    match = re.match(
        r"^\s*(\d+(?:\.\d+)?)\s*([a-zA-Z]*)\s+(.+?)\s*$",
        text,
    )

    if not match:
        return 1.0, text, "serving"

    quantity = float(match.group(1))
    possible_unit = match.group(2).lower()
    food_query = match.group(3).strip()

    gram_units = {
        "g", "gram", "grams", "kg", "kilogram", "kilograms"
    }

    if possible_unit in gram_units:
        if possible_unit in {"kg", "kilogram", "kilograms"}:
            quantity *= 1000
        return quantity, food_query, "grams"

    # "2 eggs", "3 bananas", etc.
    # The quantity is interpreted using USDA servingSize when available.
    if possible_unit:
        food_query = f"{possible_unit} {food_query}"

    return quantity, food_query, "serving"


def calculate_nutrition(
    food,
    calories_per_100g,
    protein_per_100g,
    carbs_per_100g,
    fat_per_100g,
    quantity,
    unit,
):
    """
    Calculate nutrition for the requested quantity.

    For gram input:
        values are scaled from the USDA per-100-g values.

    For serving/count input:
        USDA servingSize is used when available.
        If no serving size is available, the app asks the user to
        use grams instead.
    """
    serving_size = food.get("servingSize")
    serving_unit = str(food.get("servingSizeUnit", "")).lower()

    if unit == "grams":
        factor = quantity / 100.0
        return (
            calories_per_100g * factor,
            protein_per_100g * factor,
            carbs_per_100g * factor,
            fat_per_100g * factor,
            f"{quantity:g} g",
        )

    # Try to use USDA serving size for count/serving input.
    if serving_size and serving_unit in {"g", "gram", "grams"}:
        total_grams = quantity * float(serving_size)
        factor = total_grams / 100.0

        return (
            calories_per_100g * factor,
            protein_per_100g * factor,
            carbs_per_100g * factor,
            fat_per_100g * factor,
            f"{quantity:g} serving(s) × {float(serving_size):g} g",
        )

    return None


# ---------------------------------------------------------
# Pie chart
# ---------------------------------------------------------
def plot_nutrition_chart(protein, carbohydrates, fat, food_name):
    labels = ["Protein", "Carbohydrates", "Fat"]
    values = [protein, carbohydrates, fat]

    # Avoid a pie-chart error when all macros are zero.
    if sum(values) <= 0:
        st.warning("No protein/carbohydrate/fat values were returned for this food.")
        return

    fig, ax = plt.subplots(figsize=(7, 5))

    ax.pie(
        values,
        labels=labels,
        colors=["#3B82F6", "#EF4444", "#FACC15"],
        autopct="%1.1f%%",
        startangle=90,
        shadow=True,
    )

    ax.set_title(f"Nutritional Breakdown of {food_name}")
    ax.axis("equal")

    st.pyplot(fig, clear_figure=True)


# ---------------------------------------------------------
# Streamlit UI
# ---------------------------------------------------------
st.set_page_config(
    page_title="Food Nutrition Analyzer",
    page_icon="🥗",
    layout="centered",
)

st.title("🥗 Food Nutrition Analyzer")
st.write(
    "Enter a food and quantity to calculate calories, protein, "
    "carbohydrates and fat using USDA FoodData Central."
)

with st.sidebar:
    st.header("USDA API")

    entered_key = st.text_input(
        "USDA API Key",
        value="" if USDA_API_KEY == "DEMO_KEY" else USDA_API_KEY,
        type="password",
        help="Get a free API key from USDA FoodData Central / data.gov.",
    )

    if entered_key.strip():
        USDA_API_KEY = entered_key.strip()

    st.info(
        "For testing you can use DEMO_KEY. "
        "A personal USDA API key is recommended for regular use."
    )


food_input = st.text_input(
    "Enter food item",
    placeholder="Example: 2 eggs or 100 grams chicken breast",
)

if st.button("Analyze Nutrition", type="primary"):

    if not food_input.strip():
        st.warning("Please enter a food item.")
        st.stop()

    quantity, food_query, input_unit = parse_food_input(food_input)

    with st.spinner("Searching USDA FoodData Central..."):
        try:
            food_summary = search_food(food_query)

            if not food_summary:
                st.error(f"No food found for: {food_query}")
                st.stop()

            food_data = get_food_details(
                food_summary["fdcId"],
                USDA_API_KEY,
            )

        except Exception as exc:
            st.error(f"Could not retrieve food data: {exc}")
            st.stop()

    food_name = food_data.get("description", food_query)

    (
        calories_per_100g,
        protein_per_100g,
        carbs_per_100g,
        fat_per_100g,
    ) = get_nutrients(food_data)

    result = calculate_nutrition(
        food_data,
        calories_per_100g,
        protein_per_100g,
        carbs_per_100g,
        fat_per_100g,
        quantity,
        input_unit,
    )

    if result is None:
        st.warning(
            "USDA did not provide a gram-based serving size for this food. "
            "Please enter the quantity in grams, for example: "
            "'100 grams chicken breast'."
        )
        st.stop()

    calories, protein, carbohydrates, fat, quantity_label = result

    st.success(f"Nutrition found for: {food_name}")

    st.subheader("Nutrition Information")

    col1, col2 = st.columns(2)

    with col1:
        st.metric("Calories", f"{calories:.2f} kcal")
        st.metric("Protein", f"{protein:.2f} g")

    with col2:
        st.metric("Carbohydrates", f"{carbohydrates:.2f} g")
        st.metric("Fat", f"{fat:.2f} g")

    st.caption(f"Quantity used: {quantity_label}")

    st.subheader("Nutrition Chart")

    plot_nutrition_chart(
        protein,
        carbohydrates,
        fat,
        food_name,
    )

    with st.expander("USDA Food Information"):
        st.write(f"**Food:** {food_name}")
        st.write(f"**FDC ID:** {food_data.get('fdcId')}")
        st.write(
            f"**USDA serving size:** "
            f"{food_data.get('servingSize', 'Not available')} "
            f"{food_data.get('servingSizeUnit', '')}"
        )

st.divider()

st.caption(
    "Nutrition data provided through USDA FoodData Central. "
    "Values depend on the USDA food record selected."
)
