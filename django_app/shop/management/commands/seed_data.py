import random
from datetime import timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.utils import timezone
from faker import Faker

from shop.models import Category, Customer, Order, OrderItem, Product

CATEGORIES = [
    ("Electrónica", "Dispositivos, gadgets y accesorios electrónicos"),
    ("Hogar", "Artículos para el hogar y la cocina"),
    ("Ropa", "Prendas de vestir para todas las edades"),
    ("Deportes", "Equipamiento y ropa deportiva"),
    ("Libros", "Libros físicos de diversos géneros"),
    ("Juguetes", "Juguetes y juegos para niños"),
    ("Belleza", "Cosméticos y cuidado personal"),
    ("Alimentos", "Productos alimenticios envasados"),
]

PRODUCT_WORDS = {
    "Electrónica": ["Audífonos", "Cargador USB-C", "Mouse inalámbrico", "Teclado mecánico",
                    "Parlante Bluetooth", "Cámara web", "Power bank", "Hub USB", "Monitor 24\"", "Smartwatch"],
    "Hogar": ["Sartén antiadherente", "Set de cuchillos", "Lámpara de escritorio", "Organizador plástico",
              "Juego de sábanas", "Cafetera", "Licuadora", "Aspiradora de mano", "Cortina blackout", "Set de toallas"],
    "Ropa": ["Playera algodón", "Jeans slim fit", "Chaqueta impermeable", "Sudadera con capucha",
             "Vestido casual", "Camisa formal", "Shorts deportivos", "Calcetines pack x6", "Gorra", "Bufanda"],
    "Deportes": ["Balón de fútbol", "Mancuernas 5kg", "Tapete de yoga", "Bicicleta urbana",
                 "Guantes de boxeo", "Cuerda para saltar", "Mochila deportiva", "Botella térmica",
                 "Banda de resistencia", "Casco para ciclismo"],
    "Libros": ["Novela de misterio", "Libro de cocina", "Guía de viaje", "Cómic ilustrado",
               "Libro de autoayuda", "Cuento infantil", "Novela histórica", "Manual técnico",
               "Poesía contemporánea", "Biografía"],
    "Juguetes": ["Set de bloques", "Muñeco de acción", "Rompecabezas 500 piezas", "Auto a control remoto",
                 "Juego de mesa", "Peluche", "Cocina de juguete", "Kit de plastilina", "Dron de juguete", "Patineta"],
    "Belleza": ["Crema hidratante", "Shampoo reparador", "Set de brochas", "Perfume", "Protector solar",
                "Labial mate", "Esmalte de uñas", "Mascarilla facial", "Aceite corporal", "Kit de manicure"],
    "Alimentos": ["Café en grano", "Miel orgánica", "Barras de granola", "Té surtido", "Aceite de oliva",
                  "Pasta artesanal", "Chocolate 70% cacao", "Snack mix", "Salsa picante", "Cereal integral"],
}

COUNTRIES = ["México", "Colombia", "Chile", "Argentina", "Perú", "España", "Estados Unidos", "Ecuador"]

ORDER_STATUS_WEIGHTS = [
    ("paid", 0.35),
    ("shipped", 0.35),
    ("pending", 0.15),
    ("cancelled", 0.15),
]


def weighted_status():
    r = random.random()
    acc = 0.0
    for status, weight in ORDER_STATUS_WEIGHTS:
        acc += weight
        if r <= acc:
            return status
    return ORDER_STATUS_WEIGHTS[-1][0]


class Command(BaseCommand):
    help = "Genera un esquema de datos dummy (tienda) para el laboratorio: categorías, productos, clientes, órdenes."

    def handle(self, *args, **options):
        if Category.objects.exists():
            self.stdout.write("Ya existen datos, se omite el seed (idempotente).")
            return

        random.seed(42)
        fake = Faker()
        Faker.seed(42)

        self.stdout.write("Creando categorías...")
        categories = {
            name: Category.objects.create(name=name, description=desc)
            for name, desc in CATEGORIES
        }

        self.stdout.write("Creando productos...")
        products = []
        sku_counter = 1
        for cat_name, words in PRODUCT_WORDS.items():
            for word in words:
                price = Decimal(random.randrange(99, 250000)) / 100
                products.append(
                    Product(
                        category=categories[cat_name],
                        name=word,
                        sku=f"SKU-{sku_counter:04d}",
                        price=price,
                        stock=random.randint(0, 500),
                    )
                )
                sku_counter += 1
        Product.objects.bulk_create(products)
        products = list(Product.objects.all())

        self.stdout.write("Creando clientes...")
        customers = []
        seen_emails = set()
        while len(customers) < 30:
            name = fake.name()
            email = fake.unique.email()
            if email in seen_emails:
                continue
            seen_emails.add(email)
            signup_date = timezone.now().date() - timedelta(days=random.randint(30, 730))
            customers.append(
                Customer(
                    name=name,
                    email=email,
                    country=random.choice(COUNTRIES),
                    signup_date=signup_date,
                )
            )
        Customer.objects.bulk_create(customers)
        customers = list(Customer.objects.all())

        self.stdout.write("Creando órdenes y sus artículos...")
        today = timezone.now().date()
        order_items = []
        for _ in range(150):
            customer = random.choice(customers)
            order_date = today - timedelta(days=random.randint(0, 365))
            order = Order.objects.create(
                customer=customer,
                order_date=order_date,
                status=weighted_status(),
            )
            for _ in range(random.randint(1, 5)):
                product = random.choice(products)
                quantity = random.randint(1, 4)
                order_items.append(
                    OrderItem(
                        order=order,
                        product=product,
                        quantity=quantity,
                        unit_price=product.price,
                    )
                )
        OrderItem.objects.bulk_create(order_items)

        self.stdout.write(self.style.SUCCESS(
            f"Listo: {len(categories)} categorías, {len(products)} productos, "
            f"{len(customers)} clientes, 150 órdenes, {len(order_items)} artículos de orden."
        ))
