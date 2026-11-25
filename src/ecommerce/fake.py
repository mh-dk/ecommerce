import random
from tqdm import tqdm
from faker import Faker
from sqlalchemy import delete
from ecommerce.config import (
    LOCUST_LOGIN_PHONE,
    LOCUST_LOGIN_PASSWORD
)
from ecommerce.core import Session
from ecommerce.users import service as users_service
from ecommerce.users.models import (
    User,
    UserIn
)
from ecommerce.users.exceptions import (
    DuplicatePhoneNumber
)
from ecommerce.vendors import service as vendors_service
from ecommerce.vendors.models import (
    Vendor,
    VendorIn
)
from ecommerce.vendors.execptions import (
    VendorDoesNotExist
)
from ecommerce.products import service as products_service
from ecommerce.products.models import (
    Product,
    ProductIn
)

NUMBER_OF_SAMPLES = 100_000
faker = Faker('fa_IR')

def phone_number():
    return faker.random_element([
        "0910", "0912", "0913", "0914",
        "0915", "0916", "0917", "0918",
        "0919", "0935", "0936", "0937",
        "0938", "0939", "0901", "0902",
        "0903", "0905", "0920", "0921",
        "0990", "0991", "0992", "0993"
    ]) + "".join(
        str(faker.random_int(0, 9)) for _ in range(7)
    )

def main():
    fake_user_start = None
    fake_user_end = None

    fake_vendor_start = None
    fake_vendor_end = None

    print("[ Initializing inserting fake data to into database ]")
    with Session.begin() as session:
        # first, clearing the database
        print("clearing the database")
        session.execute(delete(Product))
        session.execute(delete(Vendor))
        session.execute(delete(User))
        print("clearing the database done")
        # fake users
        print("Generating users...")
        for _ in tqdm(range(NUMBER_OF_SAMPLES)):
            while True:
                try:
                    user = users_service.create_user(
                        UserIn(
                            firstname=faker.first_name(),
                            lastname=faker.last_name(),
                            phone=phone_number(),
                            email=faker.email(),
                            password=LOCUST_LOGIN_PASSWORD or faker.password(),
                        ),
                        session
                    )
                    break
                except DuplicatePhoneNumber:
                    continue
            if not fake_user_start:
                fake_user_start = user.id
        fake_user_end = user.id
        if LOCUST_LOGIN_PHONE and LOCUST_LOGIN_PASSWORD:
            print("creating locust default user")
            try:
                fake_user_end = users_service.create_user(
                    UserIn(
                        firstname="locust",
                        lastname="load test",
                        phone=LOCUST_LOGIN_PHONE,
                        password=LOCUST_LOGIN_PASSWORD,
                    ),
                    session
                ).id
            except DuplicatePhoneNumber:
                print("JACKPOT! we randomly generated default locust user what are the chances!")
        print("generating users finished")

        # fake vendors
        print("Generating vendors...")
        for _ in tqdm(range(NUMBER_OF_SAMPLES)):
            while True:
                user = users_service.by_id(
                    random.randint((fake_user_start or 0), fake_user_end), 
                    session
                )
                if user:
                    break
            vendor = vendors_service.create_vendor(
                VendorIn(
                    name=faker.user_name(),
                    city="qom",
                    province="qom"
                ),
                user,
                session
            )
            if not fake_vendor_start:
                fake_vendor_start = vendor.id
        fake_vendor_end = vendor.id
        print("generating vendors finished")

        # fake products
        print("Generating products...")
        for _ in tqdm(range(NUMBER_OF_SAMPLES)):
            while True:
                try:
                    product = products_service.create_product(
                        ProductIn(
                            vendor_id=random.randint((fake_vendor_start or 0)+1, fake_vendor_end-1),
                            description=faker.text(200),
                            price=faker.random.randint(1_000_000, 100_000_000_000),
                            stock=random.randint(0, 100)
                        ),
                        session
                    )
                    break
                except VendorDoesNotExist:
                    continue
        print("generating products finished")
