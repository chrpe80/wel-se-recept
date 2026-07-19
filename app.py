from flask import Flask, render_template, request, flash, redirect, url_for
import flask_login
from pymongo import errors
from dotenv import load_dotenv
from bson.objectid import ObjectId
import os
import re
from db import db

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY")

login_manager = flask_login.LoginManager()
login_manager.init_app(app)
login_manager.login_view = "login"


class User(flask_login.UserMixin):
    def __init__(self, user):
        self.id = str(user["_id"])
        self.email = user["email"]


@login_manager.user_loader
def load_user(user_id):
    col = db.get_collection("users")

    user = col.find_one({
        "_id": ObjectId(user_id)
    })

    if user:
        return User(user)

    return None


def is_correct_pattern(string: str):
    pattern = r"^([A-Za-zÅÄÖåäö][A-Za-zÅÄÖåäö \-]*[A-Za-zÅÄÖåäö]*),([0-9]+(?:\.[0-9]+)?),(tsk|msk|krm|dl|cl|ml|l|g|kg|hg|st|pkt|förp)$"
    check = re.match(pattern, string)
    return bool(check)


def finalize_ingredients(lines: list):
    ingredients = [[n.capitalize(), float(qty), unit] for n, qty, unit in (line.split(",") for line in lines)]
    return ingredients


def add_recipe_to_db(recipe: dict):
    col = db.get_collection("recipes")
    col.insert_one(recipe)


def fix_ingredients_for_update(ingredients):
    updated_ingredients = []
    for ingredient in ingredients:
        ingredient[1] = str(ingredient[1])
        ingredient = ",".join(ingredient)
        updated_ingredients.append(ingredient)
    return "\n".join(updated_ingredients)


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/login/", methods=["GET", "POST"])
def login():
    if request.method == "POST":

        email = request.form.get("email")
        password = request.form.get("password")

        col = db.get_collection("users")

        user = col.find_one({
            "email": email
        })

        if user and user["password"] == password:
            flask_login.login_user(User(user))
            return redirect(url_for("create_recipe"))

        flash("Fel e-post eller lösenord.")

    return render_template("login.html")


@app.route("/logout/")
def logout():
    flask_login.logout_user()
    flash("Du är utloggad.")
    return redirect(url_for("login"))


@app.route("/info/")
def info():
    return render_template("info.html")


@app.route('/create_recipe', methods=["GET", "POST"])
@flask_login.login_required
def create_recipe():
    if request.method == "POST":
        recipe = {}

        name = request.form.get("name")
        match bool(name):
            case True:
                recipe["name"] = name.capitalize()
            case False:
                flash("Namnge receptet.")
                return render_template("create-recipe.html")

        description = request.form.get("description")
        match bool(description):
            case True:
                recipe["description"] = description
            case False:
                flash("Lägg till en beskrivning.")
                return render_template("create-recipe.html")

        ingredients_raw = request.form.get("ingredients")
        match bool(ingredients_raw):
            case True:
                lines = ingredients_raw.splitlines()
                if all([is_correct_pattern(line) for line in lines]):
                    ingredients = finalize_ingredients(lines)
                    recipe["ingredients"] = ingredients

                else:
                    flash("Du har skrivit in ingredienserna på fel sätt, vg se hjälpavsnittet.")
                    return render_template("create-recipe.html")

            case False:
                flash("Receptet måste ha ingredienser.")
                return render_template("create-recipe.html")

        instructions = request.form.get("instructions")
        match bool(instructions):
            case True:
                recipe["instructions"] = instructions
            case False:
                flash("Lägg till instruktioner.")
                return render_template("create-recipe.html")

        categories = [item.lower() for item in request.form.getlist("categories")]
        match bool(categories):
            case True:
                recipe["categories"] = categories
            case False:
                flash("Kryssa i åtminstone en kategori.")
                return render_template("create-recipe.html")

        try:
            add_recipe_to_db(recipe=recipe)
            flash("Operationen lyckades")

        except errors.PyMongoError:
            flash("Operationen misslyckades - PyMongoError")

    return render_template("create-recipe.html")


@app.route('/search_by_category/', methods=["GET", "POST"])
def search_by_category():
    categories = (
        "Gratänger och pajer",
        "Såser och dressingar",
        "Sallader",
        "Grytor",
        "Julmat",
        "Soppor",
        "Kryddblandningar och marinader",
        "Drycker",
        "Pålägg",
        "Bröd",
        "Fest",
        "Annat"
    )

    if request.method == "POST":
        category = request.form.get("category")
        if category:
            col = db.get_collection("recipes")
            raw_results = col.find({})
            results = [r for r in raw_results if category.lower() in r["categories"]]
            return render_template("show-results.html", results=results, category=category)
        else:
            flash("Du måste välja en kategori.")
            return render_template("search.html", categories=categories)

    return render_template("search.html", categories=categories)


@app.route('/show_recipe/<object_id>', methods=["GET", "POST"])
def show_recipe(object_id):
    object_id = ObjectId(object_id)
    col = db.get_collection("recipes")
    recipe = col.find_one({"_id": object_id})

    if request.method == "POST":
        qty = request.form.get("qty")
        if qty and qty.isnumeric():
            qty = float(qty)
            for ingredient in recipe["ingredients"]:
                ingredient[1] = ingredient[1] * qty

        else:
            flash("Antingen saknas kvantitet eller så har du angett fel datatyp. Vg se hjälpavsnittet.")
            return render_template("show-recipe.html", recipe=recipe)

        return render_template("show-recipe.html", recipe=recipe)

    return render_template("show-recipe.html", recipe=recipe)


@app.route('/update_recipe/<object_id>', methods=["GET", "POST"])
@flask_login.login_required
def update_recipe(object_id):
    object_id = ObjectId(object_id)
    col = db.get_collection("recipes")
    recipe = col.find_one({"_id": object_id})
    recipe["ingredients"] = fix_ingredients_for_update(recipe["ingredients"])

    if request.method == "POST":
        updated_recipe = {}

        name = request.form.get("name")
        match bool(name):
            case True:
                updated_recipe["name"] = name.capitalize()
            case False:
                flash("Namnge receptet.")
                return render_template("update-recipe.html", recipe=recipe)

        description = request.form.get("description")
        match bool(description):
            case True:
                updated_recipe["description"] = description
            case False:
                flash("Lägg till en beskrivning.")
                return render_template("update-recipe.html", recipe=recipe)

        ingredients_raw = request.form.get("ingredients")
        match bool(ingredients_raw):
            case True:
                lines = ingredients_raw.splitlines()
                if all([is_correct_pattern(line) for line in lines]):
                    ingredients = finalize_ingredients(lines)
                    updated_recipe["ingredients"] = ingredients

                else:
                    flash("Du har skrivit in ingredienserna på fel sätt, vg se hjälpavsnittet.")
                    return render_template("update-recipe.html", recipe=recipe)

            case False:
                flash("Receptet måste ha ingredienser.")
                return render_template("update-recipe.html", recipe=recipe)

        instructions = request.form.get("instructions")
        match bool(instructions):
            case True:
                updated_recipe["instructions"] = instructions
            case False:
                flash("Lägg till instruktioner.")
                return render_template("update-recipe.html", recipe=recipe)

        categories = [item.lower() for item in request.form.getlist("categories")]
        match bool(categories):
            case True:
                updated_recipe["categories"] = categories
            case False:
                flash("Kryssa i åtminstone en kategori.")
                return render_template("update-recipe.html", recipe=recipe)

        query_filter = {'_id': object_id}
        update_operation = {'$set': updated_recipe}

        try:
            col.update_one(query_filter, update_operation)
            flash("Operationen lyckades.")
            return redirect(url_for("show_recipe", object_id=object_id))

        except errors.PyMongoError:
            flash("Operationen misslyckades - PyMongoError.")

    return render_template("update-recipe.html", recipe=recipe)


@app.route("/delete_recipe/<object_id>", methods=["POST"])
@flask_login.login_required
def delete_recipe(object_id):
    object_id = ObjectId(object_id)
    col = db.get_collection("recipes")
    try:
        col.delete_one({"_id": object_id})
        flash("Receptet raderades.")
    except errors.PyMongoError:
        flash("Operationen misslyckades - PyMongoError.")

    return redirect(url_for("create_recipe"))


if __name__ == '__main__':
    app.run()
