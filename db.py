from pymongo import MongoClient
from pymongo.server_api import ServerApi
from dotenv import load_dotenv
import os

load_dotenv()

uri = os.getenv("URI")

client = MongoClient(uri, server_api=ServerApi('1'))

db = client.get_database("wel_recipes")