"""Made-up samples to write the rules for the language of code against."""

CODE: dict[str, tuple[str, ...]] = {
    "Python": (
        "def add(a, b):\n    return a + b",
        "import os\nfor name in os.listdir('.'):\n    print(name)",
        "from pathlib import Path\n\nclass Store:\n    def __init__(self, root):\n"
        "        self.root = Path(root)",
        "total = 0\nfor n in range(10):\n    total += n\nprint(total)",
        "if x > 0:\n    print('positive')\nelif x < 0:\n    print('negative')",
        "with open('a.txt') as f:\ndata = f.read()\nwords = data.split()",
        'squares = [n * n for n in range(5)]\nprint(f"got {squares}")',
        "try:\nvalue = int(text)\nexcept ValueError:\nvalue = None",
        "@dataclass\nclass Point:\n    x: float\n    y: float = 0.0",
        "def main():\n    pass\n\nif __name__ == \u201c__main__\u201d:\n    main()",
        "stack = []\nstack.append(1)\nx = stack.pop()",
        "result = {k: v for k, v in d.items() if v}",
    ),
    "JavaScript": (
        "const total = items.reduce((sum, x) => sum + x, 0);\nconsole.log(total);",
        "function add(a, b) {\n  return a + b;\n}\nconsole.log(add(1, 2));",
        "const fs = require('fs');\nfs.readFile('a.txt', (err, data) => {\n"
        "  if (err) throw err;\n});",
        "let count = 0;\nbutton.addEventListener('click', () => {\n  count++;\n});",
        'export default function App() {\n  return <div className="app">Hi</div>;\n}',
        "document.getElementById('name').value = '';\nif (a === b) {\n  alert(a);\n}",
        "async function load() {\nconst res = await fetch(url);\nreturn res.json();\n}",
        "module.exports = {\n  port: 3000,\n};",
        "function factorial(n) {\n  if (n <= 1) return 1;\n  return n;\n}",
        "app.get('/', (req, res) => {\n  res.send('ok');\n});",
    ),
    "TypeScript": (
        "function add(a: number, b: number): number {\n  return a + b;\n}",
        "interface User {\n  name: string;\n  age?: number;\n}",
        "type Point = { x: number; y: number };\nconst p: Point = { x: 1, y: 2 };",
        "export class Store<T> {\n  private items: T[] = [];\n"
        "  add(item: T): void {\n    this.items.push(item);\n  }\n}",
        "enum Color {\n  Red,\n  Green,\n}\nconst c: Color = Color.Red;",
        "const names: string[] = users.map((u: User) => u.name);",
        "function greet(person: Person): void {\n  console.log(person);\n}",
    ),
    "Java": (
        "public class Main {\n    public static void main(String[] args) {\n"
        '        System.out.println("Hello");\n    }\n}',
        "import java.util.ArrayList;\nimport java.util.List;",
        "List<String> names = new ArrayList<>();\nfor (String n : names) {\n"
        "    System.out.println(n);\n}",
        "@Override\npublic String toString() {\n    return this.name;\n}",
        "private final int size;\n\npublic int getSize() {\n    return size;\n}",
        "package com.example.app;\n\npublic interface Shape {\n    double area();\n}",
        "public int sum(int[] a) {\n  int s = 0;\n  return s;\n}",
        "        if (map.containsKey(key)) {\n            map.put(key, 1);\n        }",
    ),
    "C": (
        '#include <stdio.h>\n\nint main(void) {\n    printf("Hello\\n");\n'
        "    return 0;\n}",
        "int *p = malloc(n * sizeof(int));\nif (p == NULL) return 1;\nfree(p);",
        "#include <stdlib.h>\n#include <string.h>\n#define MAX 100",
        "struct node {\n    int value;\n    struct node *next;\n};",
        'scanf("%d", &n);\nfor (i = 0; i < n; i++)\n    printf("%d ", a[i]);',
        "typedef struct {\nchar name[20];\nint age;\n} Person;\n\n"
        'void show(Person *p) {\nprintf("%s\\n", p->name);\n}',
        'FILE *f = fopen("a.txt", "r");\nif (!f) { exit(1); }',
    ),
    "C++": (
        "#include <iostream>\nusing namespace std;\n\nint main() {\n"
        '    cout << "Hello" << endl;\n    return 0;\n}',
        "std::vector<int> v = {1, 2, 3};\nfor (auto x : v) std::cout << x;",
        "template <typename T>\nT max(T a, T b) {\n    return a > b ? a : b;\n}",
        "class Shape {\npublic:\n    virtual double area() const = 0;\n"
        "private:\n    int id;\n};",
        "cin >> n;\nvector<int> a(n);\nsort(a.begin(), a.end());",
        "auto p = std::make_unique<Node>(1);\np->next = nullptr;",
    ),
    "C#": (
        "using System;\n\nclass Program {\n    static void Main(string[] args) {\n"
        '        Console.WriteLine("Hi");\n    }\n}',
        "public string Name { get; set; }\npublic int Age { get; set; }",
        "var list = new List<int>();\nforeach (var x in list)\n{\n"
        "    Console.WriteLine(x);\n}",
        "namespace Shop.Models\n{\n    public class Order\n    {\n    }\n}",
        "public async Task<string> LoadAsync()\n{\n    return await File."
        "ReadAllTextAsync(path);\n}",
        "public void Save(Order order)\n{\n    _db.SaveChanges();\n}",
        "var names = items.Select(x => x.Name).ToList();",
    ),
    "Go": (
        'package main\n\nimport "fmt"\n\nfunc main() {\n    fmt.Println("hi")\n}',
        "func add(a int, b int) int {\n    return a + b\n}",
        "f, err := os.Open(name)\nif err != nil {\n    return err\n}\ndefer f.Close()",
        "type Server struct {\n    Addr string\n    Port int\n}\n\n"
        "func (s *Server) Start() error {\n    return nil\n}",
        "ch := make(chan int)\ngo func() {\n    ch <- 1\n}()",
        "m := map[string]int{}",
    ),
    "Rust": (
        'fn main() {\n    println!("Hello");\n}',
        "let mut total = 0;\nfor x in &values {\n    total += x;\n}",
        "use std::collections::HashMap;\n\nfn count(s: &str) -> HashMap<char, u32> {",
        "#[derive(Debug)]\npub struct Point {\n    pub x: i32,\n}",
        "impl Display for Point {\n    fn fmt(&self, f: &mut Formatter) -> Result {",
        "match value {\n    Some(x) => x,\n    None => 0,\n}\nlet v = Vec::new();",
        'let s = String::from("hello");\nlet len = s.len();',
    ),
    "PHP": (
        "<?php\necho 'hi';\n?>",
        "$total = 0;\nforeach ($items as $item) {\n    $total += $item->price;\n}",
        'function greet($name) {\n    return "Hello " . $name;\n}',
        "$user = array('name' => 'Asha', 'age' => 30);\necho $user['name'];",
        "public function getName() {\n    return $this->name;\n}",
    ),
    "Ruby": (
        'def greet(name)\n  puts "Hello #{name}"\nend',
        "[1, 2, 3].each do |n|\n  puts n\nend",
        "class Order < Base\n  attr_accessor :total\n\n  def initialize(total)\n"
        "    @total = total\n  end\nend",
        "require 'json'\ndata = JSON.parse(File.read('a.json'))\nputs data.keys",
        "users.map { |u| u.name }.compact",
        "    validates :name, presence: true\n    has_many :orders",
    ),
    "SQL": (
        "SELECT name, age FROM users WHERE age > 18;",
        "CREATE TABLE users (\n  id INTEGER PRIMARY KEY,\n  name VARCHAR(50)\n);",
        "INSERT INTO orders (id, total) VALUES (1, 250);",
        "select c.name, count(*)\nfrom customers c\njoin orders o on o.cid = c.id\n"
        "group by c.name;",
        "UPDATE accounts SET balance = balance - 100 WHERE id = 7;",
        "SELECT *\nFROM sales\nORDER BY day DESC\nLIMIT 10",
    ),
    "HTML": (
        "<!DOCTYPE html>\n<html>\n<head><title>Hi</title></head>\n</html>",
        '<div class="box">\n  <h1>Title</h1>\n  <p>Text</p>\n</div>',
        '<ul>\n<li><a href="/">Home</a></li>\n</ul>',
        '<form action="/send" method="post">\n<input type="text" name="q">\n'
        "<button>Go</button>\n</form>",
    ),
    "CSS": (
        "body {\n  margin: 0;\n  font-family: sans-serif;\n}",
        ".box > p:hover {\n  color: #333;\n  padding: 4px 8px;\n}",
        "#main { display: flex; width: 100%; }",
        "@media (max-width: 600px) {\n  .nav { display: none; }\n}",
        "  display: grid;\n  grid-template-columns: 1fr 2fr;\n  gap: 1rem;\n}",
    ),
    "Shell": (
        '#!/bin/bash\nset -e\necho "start"',
        "git clone https://example.org/a.git\ncd a\nmake",
        "pip install numpy pandas",
        'for f in *.txt; do\n  wc -l "$f"\ndone',
        "$ docker run -it ubuntu bash",
        'if [ -z "$HOME" ]; then\n  export HOME=/root\nfi',
        "sudo apt-get update\nsudo apt-get install -y curl",
        "cat access.log | grep 500 | awk '{print $1}' | sort | uniq -c",
        "systemctl restart nginx && systemctl status nginx --no-pager",
    ),
    "JSON": (
        '{\n  "name": "a",\n  "version": "1.0.0",\n  "private": true\n}',
        '[{"id": 1, "tags": ["x"]}, {"id": 2, "tags": []}]',
        '{\n"name": "a",\n"scripts": {\n"test": "run"\n},\n',
        '  "compilerOptions": {\n    "strict": true\n  }',
    ),
    "YAML": (
        'version: "3"\nservices:\n  web:\n    image: nginx\n    ports:\n'
        '      - "80:80"',
        "apiVersion: v1\nkind: Pod\nmetadata:\n  name: web\nspec:\n  containers:\n"
        "  - name: web\n    image: nginx",
        "name: ci\non: [push]\njobs:\nbuild:\nruns-on: ubuntu-latest\nsteps:\n"
        "- uses: actions/checkout@v4",
        "---\ndebug: true\nworkers: 4\ndatabase:\n  host: localhost\n  port: 5432",
        "image: node:20\nstages:\n  - build\n  - test",
    ),
    "R": (
        "x <- c(1, 2, 3)\nmean(x)",
        "library(ggplot2)\nggplot(df, aes(x, y)) + geom_point()",
        "square <- function(x) {\n  x^2\n}\nsapply(1:10, square)",
        "df <- data.frame(a = 1:3)\ndf %>% filter(a > 1) %>% summarise(n = n())",
        "for (i in 1:10) {\n  total <- total + i\n}",
    ),
    "Kotlin": (
        'fun main() {\n    val name = "Asha"\n    println("Hi $name")\n}',
        "data class User(val name: String, val age: Int)",
        'val names = listOf("a", "b")\nnames.forEach { println(it) }',
        "fun max(a: Int, b: Int): Int = if (a > b) a else b",
        "class Repo {\n    companion object {\n        const val SIZE = 10\n    }\n}",
    ),
    "Swift": (
        "import UIKit\n\nclass ViewController: UIViewController {\n"
        "    override func viewDidLoad() {\n        super.viewDidLoad()\n    }\n}",
        'func greet(name: String) -> String {\n    return "Hello \\(name)"\n}',
        "guard let url = URL(string: path) else { return }",
        'struct ContentView: View {\n    var body: some View {\n        Text("Hi")\n'
        "    }\n}",
        "var numbers: [Int] = []\nif let first = numbers.first {\n    print(first)\n}",
        "for i in 1...10 {\n    total += i\n}",
    ),
}

# Code that nothing tells apart, and code of languages that have no name here.
NOT_TOLD: tuple[str, ...] = (
    "x = x + 1",
    "for (i = 0; i < n; i++) {\n    sum += a[i];\n}",
    "int add(int a, int b) {\n    return a + b;\n}",
    "return result;",
    "foo(bar, baz)",
    "local t = {}\nfor i = 1, 10 do\n  t[i] = i\nend",
    'my $name = shift;\nprint "Hello $name\\n";',
    "object Main extends App {\n  val x = 1\n  println(x)\n}",
    "def twice(x: Int): Int = x * 2",
    "void main() {\n  print('hi');\n}",
    "Dim total As Integer\nFor i = 1 To 10\n  total = total + i\nNext",
    'Write-Host "Hello"\nif ($a -eq 1) { Get-ChildItem }',
    "<note>\n  <to>Asha</to>\n  <from>Ravi</from>\n</note>",
    "[server]\nhost = localhost\nport = 8080",
    'FROM python:3.12\nRUN pip install flask\nCMD ["flask", "run"]',
    "MOV AX, 1\nADD AX, BX\nJNZ loop",
    "function y = f(x)\n% squares\ny = x.^2;\nend",
    "@interface Foo : NSObject\n@property NSString *name;\n@end",
    "<table><tr><td>Total</td><td>500</td></tr></table>",
    "class Box {\n  final String label;\n  Box(this.label);\n}",
    "defmodule Greeter do\n  def hello(name) do\n    IO.puts name\n  end\nend",
)

NOT_CODE: tuple[str, ...] = (
    # Pseudo-code.
    "procedure BubbleSort(A)\n  for i \u2190 1 to n do\n    swap A[i] and A[j]\n"
    "  end for\nend procedure",
    "Algorithm 1: Binary search\nInput: sorted array A, key k\nOutput: index of k\n"
    "while low <= high do\n  mid = (low + high) / 2\nend while\nreturn -1",
    "FOR each item IN list\n  IF item > max THEN\n    SET max = item\n  END IF\n"
    "END FOR",
    "BEGIN\n  READ n\n  IF n MOD 2 = 0 THEN PRINT even\n  ELSE PRINT odd\nEND",
    "function gcd(a, b)\n  while b \u2260 0\n    t := b\n    b := a mod b\n"
    "    a := t\n  return a",
    "1. Initialise the counter to zero.\n2. For every record, add one.\n"
    "3. Return the counter.",
    "repeat\n  x <- next value\nuntil x = 0",
    "if the queue is empty then\n    return nothing\nelse\n    return the first item",
    "for i = 1 to n:\n    for j = 1 to n - i:\n        swap if a[j] > a[j+1]",
    "def search(list, key):\n  look at each item in turn\n"
    "  if it matches, return its place\n  otherwise return -1",
    "Dimensions { width: 40 cm; height: 20 cm }",
    '"Yes": she said.\n"No": he said.',
    # Formulas.
    "E = mc^2",
    "x = (-b \u00b1 \u221a(b^2 - 4ac)) / 2a",
    "f(x) = x^2 + 3x + 2\nf'(x) = 2x + 3",
    "\\sum_{i=1}^{n} i = \\frac{n(n+1)}{2}",
    "P(A|B) = P(B|A) P(A) / P(B)",
    "y_i = \\beta_0 + \\beta_1 x_i + \\epsilon_i",
    "lim_{x->0} sin(x)/x = 1",
    "F = G * (m1 * m2) / r^2\nG = 6.674e-11",
    # Logs.
    "2026-03-12 10:15:01 INFO server started on port 8080\n"
    "2026-03-12 10:15:02 WARN cache is empty",
    "[ERROR] 12:00:01 - connection refused\n[INFO] 12:00:02 - retrying",
    'Traceback (most recent call last):\n  File "app.py", line 3, in <module>\n'
    "    main()\nZeroDivisionError: division by zero",
    'Exception in thread "main" java.lang.NullPointerException\n'
    "    at com.example.Main.run(Main.java:12)\n"
    "    at com.example.Main.main(Main.java:5)",
    '127.0.0.1 - - [12/Mar/2026:10:00:00 +0530] "GET /index.html HTTP/1.1" 200 512',
    "Mar 12 10:15:01 host sshd[2201]: Accepted publickey for root from 10.0.0.1",
    "npm ERR! code ELIFECYCLE\nnpm ERR! errno 1",
    "BUILD SUCCESSFUL in 4s\n3 actionable tasks: 3 executed",
    # Tables.
    "| Name | Qty |\n|------|-----|\n| Pen  | 2   |",
    "+----+-------+\n| id | name  |\n+----+-------+\n|  1 | Asha  |\n+----+-------+",
    "Item        Qty   Rate   Amount\nPen           2   10.00   20.00\n"
    "Notebook      1   45.00   45.00",
    "Month,Sales,Profit\nJan,120,30\nFeb,140,35",
    "Date       Particulars        Debit    Credit    Balance\n"
    "01/03/26   Opening balance                        5,000.00",
    # Prose, forms and addresses.
    "Select the file from the menu, then click Open to import your data.",
    "The function of the liver is to filter blood. It can return to full size.",
    "Name: Asha Das\nDate: 12/03/2026\nAmount: 500",
    "Invoice No: 45\nGSTIN: 19AAAAA0000A1ZZ\nTotal: Rs. 1,200",
    "Dear Sir,\nPlease update my address for account 1234.\nYours faithfully,",
    "Notes:\n- bring two photographs\n- sign every page\n- use blue ink",
    "Ingredients:\n- flour: 2 cups\n- sugar: 1 cup",
    "Step 1: open the valve.\nStep 2: wait for 10 minutes.\nStep 3: close it.",
    "for more information, see the user guide: chapter 4",
    "We import goods from Nepal and export them to Bhutan.",
    "Class: X\nSection: B\nRoll: 12",
    "def.: a public class of people; let us print the list.",
    "Make sure the cat is fed. Find out more at the office.",
    "version: 2\ndate: 12 March",
    "http://example.com/page?id=5\nwww.example.org",
    "\u09a8\u09be\u09ae: \u0986\u09b6\u09be\n\u09a4\u09be\u09b0\u09bf\u0996: "
    "\u09e7\u09e8/\u09e6\u09e9/\u09e8\u09e6\u09e8\u09ec",
    "Total (A + B) = 450\nLess: discount (10%) = 45\nNet = 405",
    "Q: What is SQL?\nA: A language to select data from a database.",
    "",
    "42",
)
