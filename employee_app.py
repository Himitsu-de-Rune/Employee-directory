import sys
import sqlite3
from dataclasses import dataclass
from datetime import datetime, date, timedelta
import random
import string
import time
from typing import List, Tuple

DB_FILE = 'employees.db'

@dataclass
class Employee:
    surname: str
    name: str
    patronymic: str
    dob: date
    gender: str

    @classmethod
    def from_args(cls, fullname: str, dob_str: str, gender: str):
        parts = fullname.strip().split()
        if len(parts) != 3:
            raise ValueError('Full name must contain exactly three parts: Surname Name Patronymic')
        surname, name, patronymic = parts
        dob = datetime.strptime(dob_str, '%Y-%m-%d').date()
        gender = gender.capitalize()
        if gender not in ('Male', 'Female'):
            raise ValueError("Gender must be 'Male' or 'Female'")
        return cls(surname, name, patronymic, dob, gender)

    def age_years(self, on_date: date = None) -> int:
        if on_date is None:
            on_date = date.today()
        years = on_date.year - self.dob.year
        if (on_date.month, on_date.day) < (self.dob.month, self.dob.day):
            years -= 1
        return years

    def to_tuple(self) -> Tuple[str,str,str,str,str]:
        return (self.surname, self.name, self.patronymic, self.dob.isoformat(), self.gender)


class EmployeeDB:
    def __init__(self, db_file: str = DB_FILE):
        self.db_file = db_file
        self.conn = sqlite3.connect(self.db_file)
        # Ensure we get text as str (utf-8)
        self.conn.text_factory = str
        self.conn.execute('PRAGMA journal_mode = WAL')

    def close(self):
        self.conn.close()

    def create_table(self):
        cur = self.conn.cursor()
        cur.execute('''
        CREATE TABLE IF NOT EXISTS employees (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            surname TEXT NOT NULL,
            name TEXT NOT NULL,
            patronymic TEXT NOT NULL,
            dob TEXT NOT NULL, -- stored as ISO YYYY-MM-DD
            gender TEXT NOT NULL
        )
        ''')
        #cur.execute('CREATE INDEX IF NOT EXISTS idx_male_surname ON employees(surname) WHERE gender="Male"')
        self.conn.commit()
        print('Table `employees` created (if not exists)')

    def insert_employee(self, emp: Employee):
        cur = self.conn.cursor()
        cur.execute('INSERT INTO employees (surname,name,patronymic,dob,gender) VALUES (?,?,?,?,?)', emp.to_tuple())
        self.conn.commit()
        print('Inserted:', emp.surname, emp.name, emp.patronymic, emp.dob.isoformat(), emp.gender)

    def insert_many(self, emps: List[Employee], batch_size: int = 5000):
        cur = self.conn.cursor()
        total = 0
        tuples = [e.to_tuple() for e in emps]
        for i in range(0, len(tuples), batch_size):
            batch = tuples[i:i+batch_size]
            cur.executemany('INSERT INTO employees (surname,name,patronymic,dob,gender) VALUES (?,?,?,?,?)', batch)
            total += len(batch)
            self.conn.commit()
            print(f'Committed batch of {len(batch)} (total {total})')
        print(f'Total inserted: {total}')

    def select_all_unique_sorted(self) -> List[Employee]:
        cur = self.conn.cursor()
        cur.execute('''
            SELECT surname, name, patronymic, dob, gender
            FROM employees
            GROUP BY surname, name, patronymic, dob
            ORDER BY surname, name, patronymic
        ''')
        rows = cur.fetchall()
        results = []
        for r in rows:
            dob = datetime.strptime(r[3], '%Y-%m-%d').date()
            emp = Employee(r[0], r[1], r[2], dob, r[4])
            results.append(emp)
        return results

    def query_male_surname_F(self) -> Tuple[List[Employee], float]:
        cur = self.conn.cursor()
        start = time.perf_counter()
        cur.execute('''
            SELECT surname,name,patronymic,dob,gender 
            FROM employees 
            WHERE gender='Male' AND surname LIKE 'F%'
        ''')
        rows = cur.fetchall()
        elapsed = time.perf_counter() - start
        emps = []
        for r in rows:
            dob = datetime.strptime(r[3], '%Y-%m-%d').date()
            emps.append(Employee(r[0], r[1], r[2], dob, r[4]))
        return emps, elapsed
    
    def create_partial_index_first_letter(self):
        cur = self.conn.cursor()
        cur.execute('PRAGMA table_info(employees)')
        columns = [row[1] for row in cur.fetchall()]
        if 'surname_first' not in columns:
            cur.execute("ALTER TABLE employees ADD COLUMN surname_first CHAR(1)")
            print("Added field 'surname_first'")
        cur.execute("UPDATE employees SET surname_first = SUBSTR(surname, 1, 1)")
        print("Field 'surname_first' filled")

        cur.execute('''
            CREATE INDEX IF NOT EXISTS idx_male_surname_first
            ON employees(surname_first)
            WHERE gender='Male'
        ''')
        print("Partial index 'idx_male_surname_first' is created (if not exists)")

        self.conn.commit()

    def query_male_surname_F_with_index(self) -> Tuple[List[Employee], float]:
        cur = self.conn.cursor()
        start = time.perf_counter()
        cur.execute('''
            SELECT surname,name,patronymic,dob,gender,surname_first 
            FROM employees 
            WHERE gender='Male' AND surname_first='F'
        ''')
        rows = cur.fetchall()
        elapsed = time.perf_counter() - start
        emps = []
        for r in rows:
            dob = datetime.strptime(r[3], '%Y-%m-%d').date()
            emps.append(Employee(r[0], r[1], r[2], dob, r[4]))
        return emps, elapsed
    

# --- Helpers for large data generation ---

def random_date(start_year=1950, end_year=2018) -> date:
    start = date(start_year, 1, 1)
    end = date(end_year, 12, 31)
    delta_days = (end - start).days
    return start + timedelta(days=random.randint(0, delta_days))

SYLLABLES = [
    'al','an','ar','ben','bor','cal','cor','dan','del','den','el','en','fer','fin','gar','hal','ing','jan','ken','lor','mar','nel','or','pan','qu','ran','sel','tor','ul','van','win','yor','zen'
]

def make_name_starting_with(letter: str) -> str:
    parts = [letter + random.choice(SYLLABLES) for _ in range(1)]
    if random.random() < 0.5:
        parts.append(random.choice(SYLLABLES))
    name = ''.join(parts).capitalize()
    return name

def stream_generate_and_insert(db: EmployeeDB, total: int = 1000000, batch_size: int = 5000):
    cur_batch = []
    letters = list(string.ascii_uppercase)
    inserted = 0
    for _ in range(total):
        surname = make_name_starting_with(random.choice(letters))
        name = make_name_starting_with(random.choice(letters))
        patronymic = make_name_starting_with(random.choice(letters))
        dob = random_date(1950, 2018)
        gender = 'Male' if random.random() < 0.5 else 'Female'
        cur_batch.append(Employee(surname, name, patronymic, dob, gender))
        if len(cur_batch) >= batch_size:
            db.insert_many(cur_batch, batch_size=batch_size)
            inserted += len(cur_batch)
            cur_batch = []
            print(f'Inserted total so far: {inserted}')
    if cur_batch:
        db.insert_many(cur_batch, batch_size=batch_size)
        inserted += len(cur_batch)
    # add 100 male F...
    f_batch = [Employee(make_name_starting_with('F'), make_name_starting_with(random.choice(letters)), make_name_starting_with(random.choice(letters)), random_date(1950,2018), 'Male') for _ in range(100)]
    db.insert_many(f_batch, batch_size=batch_size)
    inserted += len(f_batch)
    print(f'Finished generation. Total inserted: {inserted}')


# --- CLI handling ---

def print_usage_and_exit():
    print('Usage: python employee_app.py <mode> [args]')
    print('Modes:')
    print(' 1                           - create table')
    print(' 2 "F M P" YYYY-MM-DD Gender - insert single employee')
    print(' 3                           - list unique employees (FIO+date) sorted')
    print(' 4                           - auto-fill 1_000_000 rows (+100 F- males)')
    print(' 5                           - query male with surname starting "F" and time the query')
    sys.exit(1)


def mode_create_table():
    db = EmployeeDB()
    db.create_table()
    db.close()


def mode_insert_single(args: List[str]):
    if len(args) < 3:
        print('Not enough arguments for mode 2')
        print_usage_and_exit()
    fullname = args[0]
    dob = args[1]
    gender = args[2]
    emp = Employee.from_args(fullname, dob, gender)
    db = EmployeeDB()
    db.create_table()
    db.insert_employee(emp)
    db.close()


def mode_list_all():
    db = EmployeeDB()
    emps = db.select_all_unique_sorted()
    db.close()
    today = date.today()
    for e in emps:
        print(f"{e.surname} {e.name} {e.patronymic} | DOB: {e.dob.isoformat()} | Gender: {e.gender} | Age: {e.age_years(today)}")
    print(f'Listed {len(emps)} unique records.')


def mode_generate_bulk():
    db = EmployeeDB()
    db.create_table()
    print('Starting bulk generation and insertion of 1_000_000 rows. This may take a long time.')
    stream_generate_and_insert(db, total=1000000, batch_size=5000)
    print(f'Bulk generation and insertion completed')
    db.close()


def mode_query_F_males():
    db = EmployeeDB()
    emps, elapsed = db.query_male_surname_F()
    db.close()
    print(f'Query returned {len(emps)} rows in {elapsed:.6f} seconds')
    for e in emps[:10]:
        print(f"{e.surname} {e.name} {e.patronymic} | DOB: {e.dob.isoformat()} | Age: {e.age_years()}")


def mode_create_partial_index_and_query_F_males():
    db = EmployeeDB()
    db.create_partial_index_first_letter()
    emps, elapsed = db.query_male_surname_F_with_index()
    db.close()
    print(f'Query returned {len(emps)} rows in {elapsed:.6f} seconds')
    for e in emps[:10]:
        print(f"{e.surname} {e.name} {e.patronymic} | DOB: {e.dob.isoformat()} | Age: {e.age_years()}")



def main(argv):
    if len(argv) < 2:
        print_usage_and_exit()
    mode = argv[1]
    if mode == '1':
        mode_create_table()
    elif mode == '2':
        if len(argv) < 5:
            print('Mode 2 requires 3 additional args: "Fullname" YYYY-MM-DD Gender')
            print_usage_and_exit()
        fullname = argv[2]
        dob = argv[3]
        gender = argv[4]
        mode_insert_single([fullname, dob, gender])
    elif mode == '3':
        mode_list_all()
    elif mode == '4':
        mode_generate_bulk()
    elif mode == '5':
        mode_query_F_males()
    elif mode == '6':
        mode_create_partial_index_and_query_F_males()
    else:
        print('Unknown mode:', mode)
        print_usage_and_exit()


if __name__ == '__main__':
    main(sys.argv)
