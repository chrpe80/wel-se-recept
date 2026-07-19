import os
import runpy
import unittest
from bson.objectid import ObjectId
from pymongo import errors
from unittest.mock import MagicMock, patch


# Avoid a real MongoDB connection when importing app/db.
os.environ.setdefault("URI", "mongodb://localhost:27017")
os.environ.setdefault("SECRET_KEY", "test-secret")

with patch("pymongo.MongoClient", return_value=MagicMock()):
    from app import (
        User,
        add_recipe_to_db,
        app,
        finalize_ingredients,
        fix_ingredients_for_update,
        is_correct_pattern,
        load_user,
    )


def sample_recipe(recipe_id=None):
    rid = recipe_id or ObjectId()
    return {
        "_id": rid,
        "name": "Pasta",
        "description": "Enkel pasta",
        "ingredients": [["Mjöl", 2.0, "dl"], ["Ägg", 1.0, "st"]],
        "instructions": "Blanda och koka.",
        "categories": ["soppor"],
    }


def recipe_form(**overrides):
    data = {
        "name": "pasta",
        "description": "Enkel pasta",
        "ingredients": "mjöl,2,dl\nägg,1,st",
        "instructions": "Blanda och koka.",
        "categories": ["Soppor"],
    }
    data.update(overrides)
    return data


class TestIsCorrectPattern(unittest.TestCase):
    def test_valid_ingredient_line(self):
        self.assertTrue(is_correct_pattern("mjöl,2.5,dl"))

    def test_valid_ingredient_with_swedish_letters(self):
        self.assertTrue(is_correct_pattern("ägg,3,st"))

    def test_valid_ingredient_with_spaces_in_name(self):
        self.assertTrue(is_correct_pattern("olja olivolja,1,msk"))

    def test_invalid_missing_unit(self):
        self.assertFalse(is_correct_pattern("mjöl,2.5"))

    def test_invalid_wrong_unit(self):
        self.assertFalse(is_correct_pattern("mjöl,2.5,cup"))

    def test_invalid_empty_string(self):
        self.assertFalse(is_correct_pattern(""))

    def test_invalid_trailing_text(self):
        self.assertFalse(is_correct_pattern("mjöl,2,dl extra"))

    def test_invalid_extra_comma_field(self):
        self.assertFalse(is_correct_pattern("mjöl,2,dl,extra"))


class TestFinalizeIngredients(unittest.TestCase):
    def test_parses_and_capitalizes_name(self):
        result = finalize_ingredients(["mjöl,2.5,dl", "ägg,3,st"])
        self.assertEqual(
            result,
            [["Mjöl", 2.5, "dl"], ["Ägg", 3.0, "st"]],
        )

    def test_single_ingredient(self):
        result = finalize_ingredients(["salt,1,tsk"])
        self.assertEqual(result, [["Salt", 1.0, "tsk"]])


class TestFixIngredientsForUpdate(unittest.TestCase):
    def test_converts_ingredients_to_newline_string(self):
        ingredients = [["Mjöl", 2.5, "dl"], ["Ägg", 3.0, "st"]]
        result = fix_ingredients_for_update(ingredients)
        self.assertEqual(result, "Mjöl,2.5,dl\nÄgg,3.0,st")

    def test_single_ingredient(self):
        ingredients = [["Salt", 1, "tsk"]]
        result = fix_ingredients_for_update(ingredients)
        self.assertEqual(result, "Salt,1,tsk")


class TestUser(unittest.TestCase):
    def test_creates_user_from_document(self):
        user_id = ObjectId()
        user = User({"_id": user_id, "email": "test@example.com"})
        self.assertEqual(user.id, str(user_id))
        self.assertEqual(user.email, "test@example.com")


class TestLoadUser(unittest.TestCase):
    @patch("app.db.get_collection")
    def test_returns_user_when_found(self, mock_get_collection):
        user_id = ObjectId()
        mock_col = MagicMock()
        mock_col.find_one.return_value = {"_id": user_id, "email": "a@b.c"}
        mock_get_collection.return_value = mock_col

        user = load_user(str(user_id))

        self.assertIsInstance(user, User)
        self.assertEqual(user.id, str(user_id))
        mock_col.find_one.assert_called_once_with({"_id": user_id})

    @patch("app.db.get_collection")
    def test_returns_none_when_missing(self, mock_get_collection):
        mock_col = MagicMock()
        mock_col.find_one.return_value = None
        mock_get_collection.return_value = mock_col

        self.assertIsNone(load_user(str(ObjectId())))


class TestAddRecipeToDb(unittest.TestCase):
    @patch("app.db.get_collection")
    def test_inserts_recipe(self, mock_get_collection):
        mock_col = MagicMock()
        mock_get_collection.return_value = mock_col
        recipe = {"name": "Pasta"}

        add_recipe_to_db(recipe)

        mock_get_collection.assert_called_once_with("recipes")
        mock_col.insert_one.assert_called_once_with(recipe)


class TestRoutes(unittest.TestCase):
    def setUp(self):
        app.config["TESTING"] = True
        app.config["SECRET_KEY"] = "test-secret"
        self.client = app.test_client()
        self.user_id = ObjectId()
        self.user_doc = {
            "_id": self.user_id,
            "email": "test@example.com",
            "password": "secret",
        }

    def login(self):
        with self.client.session_transaction() as session:
            session["_user_id"] = str(self.user_id)
            session["_fresh"] = True

    def mock_collections(self, mock_get_collection, recipes_col=None, user_doc=None):
        users_col = MagicMock()
        users_col.find_one.return_value = user_doc or self.user_doc
        recipes_col = recipes_col or MagicMock()

        def get_collection(name):
            if name == "users":
                return users_col
            return recipes_col

        mock_get_collection.side_effect = get_collection
        return users_col, recipes_col

    def test_index_ok(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)

    def test_info_ok(self):
        response = self.client.get("/info/")
        self.assertEqual(response.status_code, 200)

    def test_login_get_ok(self):
        response = self.client.get("/login/")
        self.assertEqual(response.status_code, 200)

    @patch("app.db.get_collection")
    def test_login_success_redirects(self, mock_get_collection):
        user_id = ObjectId()
        mock_col = MagicMock()
        mock_col.find_one.return_value = {
            "_id": user_id,
            "email": "test@example.com",
            "password": "secret",
        }
        mock_get_collection.return_value = mock_col

        response = self.client.post(
            "/login/",
            data={"email": "test@example.com", "password": "secret"},
            follow_redirects=False,
        )

        self.assertEqual(response.status_code, 302)
        self.assertIn("/create_recipe", response.headers["Location"])

    @patch("app.db.get_collection")
    def test_login_failure_unknown_user(self, mock_get_collection):
        mock_col = MagicMock()
        mock_col.find_one.return_value = None
        mock_get_collection.return_value = mock_col

        response = self.client.post(
            "/login/",
            data={"email": "wrong@example.com", "password": "nope"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Fel e-post eller l\xc3\xb6senord.", response.data)

    @patch("app.db.get_collection")
    def test_login_failure_wrong_password(self, mock_get_collection):
        mock_col = MagicMock()
        mock_col.find_one.return_value = {
            "_id": ObjectId(),
            "email": "test@example.com",
            "password": "secret",
        }
        mock_get_collection.return_value = mock_col

        response = self.client.post(
            "/login/",
            data={"email": "test@example.com", "password": "wrong"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Fel e-post eller l\xc3\xb6senord.", response.data)

    def test_logout_redirects_to_login(self):
        response = self.client.get("/logout/", follow_redirects=False)
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login/", response.headers["Location"])

    def test_create_recipe_requires_login(self):
        response = self.client.get("/create_recipe", follow_redirects=False)
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login/", response.headers["Location"])

    @patch("app.db.get_collection")
    def test_create_recipe_get_ok(self, mock_get_collection):
        self.mock_collections(mock_get_collection)
        self.login()
        response = self.client.get("/create_recipe")
        self.assertEqual(response.status_code, 200)

    @patch("app.add_recipe_to_db")
    @patch("app.db.get_collection")
    def test_create_recipe_success(self, mock_get_collection, mock_add):
        self.mock_collections(mock_get_collection)
        self.login()
        response = self.client.post("/create_recipe", data=recipe_form())

        self.assertEqual(response.status_code, 200)
        mock_add.assert_called_once()
        recipe = mock_add.call_args.kwargs["recipe"]
        self.assertEqual(recipe["name"], "Pasta")
        self.assertEqual(recipe["ingredients"], [["Mjöl", 2.0, "dl"], ["Ägg", 1.0, "st"]])
        self.assertEqual(recipe["categories"], ["soppor"])

    @patch("app.add_recipe_to_db")
    @patch("app.db.get_collection")
    def test_create_recipe_pymongo_error(self, mock_get_collection, mock_add):
        self.mock_collections(mock_get_collection)
        self.login()
        mock_add.side_effect = errors.PyMongoError("db down")

        response = self.client.post("/create_recipe", data=recipe_form())

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"PyMongoError", response.data)

    @patch("app.db.get_collection")
    def test_create_recipe_missing_name(self, mock_get_collection):
        self.mock_collections(mock_get_collection)
        self.login()
        response = self.client.post("/create_recipe", data=recipe_form(name=""))
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Namnge receptet.", response.data)

    @patch("app.db.get_collection")
    def test_create_recipe_missing_description(self, mock_get_collection):
        self.mock_collections(mock_get_collection)
        self.login()
        response = self.client.post("/create_recipe", data=recipe_form(description=""))
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"L\xc3\xa4gg till en beskrivning.", response.data)

    @patch("app.db.get_collection")
    def test_create_recipe_missing_ingredients(self, mock_get_collection):
        self.mock_collections(mock_get_collection)
        self.login()
        response = self.client.post("/create_recipe", data=recipe_form(ingredients=""))
        self.assertEqual(response.status_code, 200)
        self.assertIn("m\xc3\xa5ste ha ingredienser".encode("latin-1"), response.data)

    @patch("app.db.get_collection")
    def test_create_recipe_invalid_ingredients(self, mock_get_collection):
        self.mock_collections(mock_get_collection)
        self.login()
        response = self.client.post(
            "/create_recipe",
            data=recipe_form(ingredients="mjöl 2 dl"),
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("fel s\xc3\xa4tt".encode("latin-1"), response.data)

    @patch("app.db.get_collection")
    def test_create_recipe_missing_instructions(self, mock_get_collection):
        self.mock_collections(mock_get_collection)
        self.login()
        response = self.client.post("/create_recipe", data=recipe_form(instructions=""))
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"L\xc3\xa4gg till instruktioner.", response.data)

    @patch("app.db.get_collection")
    def test_create_recipe_missing_categories(self, mock_get_collection):
        self.mock_collections(mock_get_collection)
        self.login()
        data = recipe_form()
        del data["categories"]
        response = self.client.post("/create_recipe", data=data)
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Kryssa i \xc3\xa5tminstone en kategori.", response.data)

    def test_search_by_category_get_ok(self):
        response = self.client.get("/search_by_category/")
        self.assertEqual(response.status_code, 200)

    @patch("app.db.get_collection")
    def test_search_by_category_filters_results(self, mock_get_collection):
        mock_col = MagicMock()
        mock_col.find.return_value = [
            {"_id": ObjectId(), "name": "Tomatsoppa", "categories": ["soppor"]},
            {"_id": ObjectId(), "name": "Bröd", "categories": ["bröd"]},
        ]
        mock_get_collection.return_value = mock_col

        response = self.client.post(
            "/search_by_category/",
            data={"category": "Soppor"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Tomatsoppa", response.data)
        self.assertNotIn("Bröd".encode("utf-8"), response.data)

    def test_search_by_category_missing_category(self):
        response = self.client.post("/search_by_category/", data={"category": ""})
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Du m\xc3\xa5ste v\xc3\xa4lja en kategori.", response.data)

    @patch("app.db.get_collection")
    def test_show_recipe_get_ok(self, mock_get_collection):
        recipe = sample_recipe()
        mock_col = MagicMock()
        mock_col.find_one.return_value = recipe
        mock_get_collection.return_value = mock_col

        response = self.client.get(f"/show_recipe/{recipe['_id']}")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Pasta", response.data)

    @patch("app.db.get_collection")
    def test_show_recipe_scales_quantities(self, mock_get_collection):
        recipe = sample_recipe()
        mock_col = MagicMock()
        mock_col.find_one.return_value = recipe
        mock_get_collection.return_value = mock_col

        response = self.client.post(
            f"/show_recipe/{recipe['_id']}",
            data={"qty": "2"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"4.0", response.data)
        self.assertIn(b"2.0", response.data)

    @patch("app.db.get_collection")
    def test_show_recipe_invalid_quantity(self, mock_get_collection):
        recipe = sample_recipe()
        mock_col = MagicMock()
        mock_col.find_one.return_value = recipe
        mock_get_collection.return_value = mock_col

        response = self.client.post(
            f"/show_recipe/{recipe['_id']}",
            data={"qty": "1.5"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Antingen saknas kvantitet", response.data)

    def test_update_recipe_requires_login(self):
        recipe_id = ObjectId()
        response = self.client.get(f"/update_recipe/{recipe_id}", follow_redirects=False)
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login/", response.headers["Location"])

    @patch("app.db.get_collection")
    def test_update_recipe_get_ok(self, mock_get_collection):
        recipe = sample_recipe()
        recipes_col = MagicMock()
        recipes_col.find_one.return_value = recipe
        self.mock_collections(mock_get_collection, recipes_col=recipes_col)
        self.login()

        response = self.client.get(f"/update_recipe/{recipe['_id']}")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"UPPDATERA RECEPT", response.data)
        self.assertIn(b"Mj\xc3\xb6l,2.0,dl", response.data)

    @patch("app.db.get_collection")
    def test_update_recipe_success(self, mock_get_collection):
        recipe = sample_recipe()
        recipes_col = MagicMock()
        recipes_col.find_one.return_value = recipe
        self.mock_collections(mock_get_collection, recipes_col=recipes_col)
        self.login()

        response = self.client.post(
            f"/update_recipe/{recipe['_id']}",
            data=recipe_form(name="ny pasta"),
            follow_redirects=False,
        )

        self.assertEqual(response.status_code, 302)
        self.assertIn(f"/show_recipe/{recipe['_id']}", response.headers["Location"])
        recipes_col.update_one.assert_called_once()
        _, update_operation = recipes_col.update_one.call_args.args
        self.assertEqual(update_operation["$set"]["name"], "Ny pasta")

    @patch("app.db.get_collection")
    def test_update_recipe_pymongo_error(self, mock_get_collection):
        recipe = sample_recipe()
        recipes_col = MagicMock()
        recipes_col.find_one.return_value = recipe
        recipes_col.update_one.side_effect = errors.PyMongoError("db down")
        self.mock_collections(mock_get_collection, recipes_col=recipes_col)
        self.login()

        response = self.client.post(
            f"/update_recipe/{recipe['_id']}",
            data=recipe_form(),
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"PyMongoError", response.data)

    @patch("app.db.get_collection")
    def test_update_recipe_missing_name(self, mock_get_collection):
        recipe = sample_recipe()
        recipes_col = MagicMock()
        recipes_col.find_one.return_value = recipe
        self.mock_collections(mock_get_collection, recipes_col=recipes_col)
        self.login()

        response = self.client.post(
            f"/update_recipe/{recipe['_id']}",
            data=recipe_form(name=""),
        )
        self.assertIn(b"Namnge receptet.", response.data)

    @patch("app.db.get_collection")
    def test_update_recipe_missing_description(self, mock_get_collection):
        recipe = sample_recipe()
        recipes_col = MagicMock()
        recipes_col.find_one.return_value = recipe
        self.mock_collections(mock_get_collection, recipes_col=recipes_col)
        self.login()

        response = self.client.post(
            f"/update_recipe/{recipe['_id']}",
            data=recipe_form(description=""),
        )
        self.assertIn(b"L\xc3\xa4gg till en beskrivning.", response.data)

    @patch("app.db.get_collection")
    def test_update_recipe_missing_ingredients(self, mock_get_collection):
        recipe = sample_recipe()
        recipes_col = MagicMock()
        recipes_col.find_one.return_value = recipe
        self.mock_collections(mock_get_collection, recipes_col=recipes_col)
        self.login()

        response = self.client.post(
            f"/update_recipe/{recipe['_id']}",
            data=recipe_form(ingredients=""),
        )
        self.assertIn("m\xc3\xa5ste ha ingredienser".encode("latin-1"), response.data)

    @patch("app.db.get_collection")
    def test_update_recipe_invalid_ingredients(self, mock_get_collection):
        recipe = sample_recipe()
        recipes_col = MagicMock()
        recipes_col.find_one.return_value = recipe
        self.mock_collections(mock_get_collection, recipes_col=recipes_col)
        self.login()

        response = self.client.post(
            f"/update_recipe/{recipe['_id']}",
            data=recipe_form(ingredients="mjöl 2 dl"),
        )
        self.assertIn("fel s\xc3\xa4tt".encode("latin-1"), response.data)

    @patch("app.db.get_collection")
    def test_update_recipe_missing_instructions(self, mock_get_collection):
        recipe = sample_recipe()
        recipes_col = MagicMock()
        recipes_col.find_one.return_value = recipe
        self.mock_collections(mock_get_collection, recipes_col=recipes_col)
        self.login()

        response = self.client.post(
            f"/update_recipe/{recipe['_id']}",
            data=recipe_form(instructions=""),
        )
        self.assertIn(b"L\xc3\xa4gg till instruktioner.", response.data)

    @patch("app.db.get_collection")
    def test_update_recipe_missing_categories(self, mock_get_collection):
        recipe = sample_recipe()
        recipes_col = MagicMock()
        recipes_col.find_one.return_value = recipe
        self.mock_collections(mock_get_collection, recipes_col=recipes_col)
        self.login()

        data = recipe_form()
        del data["categories"]
        response = self.client.post(f"/update_recipe/{recipe['_id']}", data=data)
        self.assertIn(b"Kryssa i \xc3\xa5tminstone en kategori.", response.data)

    def test_delete_recipe_requires_login(self):
        recipe_id = ObjectId()
        response = self.client.post(f"/delete_recipe/{recipe_id}", follow_redirects=False)
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login/", response.headers["Location"])

    @patch("app.db.get_collection")
    def test_delete_recipe_redirects(self, mock_get_collection):
        recipe_id = ObjectId()
        recipes_col = MagicMock()
        self.mock_collections(mock_get_collection, recipes_col=recipes_col)
        self.login()

        response = self.client.post(
            f"/delete_recipe/{recipe_id}",
            follow_redirects=False,
        )

        self.assertEqual(response.status_code, 302)
        self.assertIn("/create_recipe", response.headers["Location"])
        recipes_col.delete_one.assert_called_once_with({"_id": recipe_id})

    @patch("app.db.get_collection")
    def test_delete_recipe_pymongo_error(self, mock_get_collection):
        recipe_id = ObjectId()
        recipes_col = MagicMock()
        recipes_col.delete_one.side_effect = errors.PyMongoError("db down")
        self.mock_collections(mock_get_collection, recipes_col=recipes_col)
        self.login()

        response = self.client.post(
            f"/delete_recipe/{recipe_id}",
            follow_redirects=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"PyMongoError", response.data)


class TestMain(unittest.TestCase):
    def test_main_runs_app(self):
        app_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "app.py")
        with patch("pymongo.MongoClient", return_value=MagicMock()):
            with patch("flask.Flask.run") as mock_run:
                runpy.run_path(app_path, run_name="__main__")
                mock_run.assert_called_once()


if __name__ == "__main__":
    unittest.main()
