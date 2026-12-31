"""The programming language of a piece of code, by rules, or none.

A wrong name weighs more than none. A name is given only where signs of that
language stand in the text and clearly outweigh those of any other, so that code
that two languages would read alike, code of a language with no name here, and
text that is no code at all, such as pseudo-code, a formula, a log or a table,
all get none. The signs are looked for line by line with the indents taken off,
since code read from a picture often loses them.
"""

import json
import re
import unicodedata
from collections import Counter

LANGUAGES = (
    "Python",
    "JavaScript",
    "TypeScript",
    "Java",
    "C",
    "C++",
    "C#",
    "Go",
    "Rust",
    "PHP",
    "Ruby",
    "SQL",
    "HTML",
    "CSS",
    "Shell",
    "JSON",
    "YAML",
    "R",
    "Kotlin",
    "Swift",
)

# Of a text, and of a line of it, so that no rule takes long.
_MAX_CHARACTERS = 20_000
_MAX_LINE = 500

_ENOUGH = 3  # Of a language's signs, for its name.
_CLEAR = 2  # By which it outweighs every other.

_QUOTES = str.maketrans("\u2018\u2019\u201c\u201d\u2212", "''\"\"-")


def _rule(pattern: str, flags: int = 0) -> re.Pattern[str]:
    return re.compile(pattern, re.MULTILINE | flags)


# Signs of pseudo-code, which reads like several languages and is none.
_PSEUDO = (
    _rule("[\u2190\u27f5\u2260\u2264\u2265\u2208\u2200]"),
    _rule(r"^end ?(?:if|for|while|procedure|function|loop)\b", re.IGNORECASE),
    _rule(r"^(?:procedure|algorithm)\b", re.IGNORECASE),
    _rule(r"^BEGIN$"),
    _rule(r"^(?:Input|Output|Require|Ensure):"),
)

# A line of plain words, and what starts a comment.
_WORDS_ONLY = re.compile(r"[A-Za-z][a-z']*(?:,? [a-z']+){3,}[.,]?$")
_COMMENT = ("#", "//", "--", "*", "/*", '"""', "'''")

# Lines of a log.
_LOG_LINE = re.compile(
    r"\[?\d{4}-\d\d-\d\d[ T]\d\d:\d\d"
    r"|\[?(?:ERROR|INFO|WARN|WARNING|DEBUG|TRACE|FATAL)\b"
    r"|at [\w.$<>]{1,200}\(.*\)$"
    r"|(?:npm|yarn) (?:ERR|WARN)"
    r"|[A-Z][a-z]{2} {1,2}\d{1,2} \d\d:\d\d:\d\d"
    r"|(?:\d{1,3}\.){3}\d{1,3} "
)
_TRACE = _rule(r"^(?:Traceback \(most recent call|Exception in thread )")

# Languages that have no name here, by what they share with none that has.
_OTHERS = (
    _rule(r"^(?:my|our) [$@%]\w|^use strict;"),  # Perl
    _rule(r"^local (?:function )?\w+ ?[=(]"),  # Lua
    _rule(r"^object \w+ extends\b|^(?:case class|trait) \w"),  # Scala
    _rule(r"^def \w+(?:\([^\n]*\))? ?: ?[A-Z][\w\[\]]* ?="),
    _rule(r"^import 'package:"),  # Dart
    _rule(r"^Dim \w+ As |^End (?:Sub|Function)\b"),  # Visual Basic
    _rule(r"\b(?:Write-Host|Write-Output|Get-ChildItem|Get-Item)\b|^param\(\$"),
    _rule(r"^(?:MOV|ADD|SUB|JMP|JNZ|JZ|PUSH|POP|CALL) [A-Za-z0-9\[]"),  # Assembly
    _rule(r"^function (?:\[[\w, ]*\]|\w+) ?= ?\w+\("),  # MATLAB
    _rule(r"^@(?:interface|implementation|property)\b|\bNSLog\("),  # Objective-C
    _rule(r"^\w+ :: [\w\[\]( ][^\n]*->"),  # Haskell
)
_DOCKER = (_rule(r"^FROM [\w./:-]+$"), _rule(r"^(?:RUN|CMD|COPY|ENTRYPOINT) "))
_DART = (_rule(r"^void main\(\)"), _rule(r"\bprint\("))
_SECTIONS = (_rule(r"^\[[\w. -]+\]$"), _rule(r"^[\w.-]+ = "))  # TOML and INI

_SHEBANG = re.compile(r"#! ?/[\w/]*(?:env )?(bash|sh|zsh|python3?|node|ruby|Rscript)\b")
_SHEBANGS = {
    "bash": "Shell",
    "sh": "Shell",
    "zsh": "Shell",
    "python": "Python",
    "python3": "Python",
    "node": "JavaScript",
    "ruby": "Ruby",
    "Rscript": "R",
}

_TAG = re.compile(
    r"<(/?)(html|head|body|title|meta|link|script|style|div|span|p|a|ul|ol|li|table"
    r"|thead|tbody|tr|td|th|caption|h[1-6]|form|input|button|label|select|option"
    r"|textarea|img|br|hr|nav|header|footer|section|article|main|strong|em)"
    r"(?=[\s/>])",
    re.IGNORECASE,
)
_TABLE_TAGS = frozenset({"table", "thead", "tbody", "tr", "td", "th", "caption", "br"})

_JSON_KEY = _rule(r'^"[^"\n]*"\s*:')

_YAML_KEY = re.compile(r"(?:- )?[a-z_][\w./-]*:(?: .*)?$")
_YAML_ITEM = re.compile(r"- \S")
_YAML_WORDS = frozenset({"true", "false", "null", "yes", "no"})

# Each sign of a language, and how much it says: 3 alone is enough.
_SIGNS: dict[str, tuple[tuple[int, re.Pattern[str]], ...]] = {
    "Python": (
        (3, _rule(r"^(?:async )?def \w+ ?\(.*\)(?: ?-> ?[^:\n]+)? ?:(?: ?#.*)?$")),
        (3, _rule(r"^from [\w.]+ import [\w*, ()]+$")),
        (3, _rule(r"^elif\b.*:$")),
        (3, _rule(r"__name__ == [\"']__main__")),
        (3, _rule(r"^except\b.*:$")),
        (3, _rule(r"^with .+ as \w+ ?:$")),
        (3, _rule(r"^@(?:dataclass|property|staticmethod|classmethod)\b")),
        (2, _rule(r"^for [\w, ]+ in .+:$")),
        (2, _rule(r"^(?:if|while) .*(?:[=<>!]=|[<>]| not | in | is ).*:$")),
        (2, _rule(r"^try ?:$")),
        (2, _rule(r"^class \w+(?:\([\w., =]*\))? ?:$")),
        (
            2,
            _rule(
                r"^import (?!UIKit|Foundation|SwiftUI|Cocoa|AppKit|Combine|java"
                r"|kotlin|android)[\w.]+(?: as \w+)?$"
            ),
        ),
        (2, _rule(r"\bprint ?\(f[\"']")),
        (2, _rule(r"\[[^\]\n]+ for \w+ in [^\]\n]+\]")),
        (1, _rule(r"\brange ?\(\w")),
        (1, _rule(r"\bprint ?\(")),
        (1, _rule(r"\bself\.\w")),
        (1, _rule(r"\b(?:None|True|False)\b")),
        (3, _rule(r"^import [\w.]+ as \w+$")),
        (3, _rule(r"\{[^}\n]+ for \w+(?:, ?\w+)* in [^}\n]+\}")),
        (3, _rule(r"^>>> \S")),
        (3, _rule(r"\blambda \w+(?:, ?\w+)* ?:")),
        (2, _rule(r"^\w+ = \[\]$")),
        (2, _rule(r"\b\w+\.append\(")),
    ),
    "JavaScript": (
        (3, _rule(r"\bconsole\.(?:log|error|warn|info)\(")),
        (3, _rule(r"\brequire\([\"']")),
        (3, _rule(r"\bmodule\.exports\b")),
        (
            3,
            _rule(
                r"\bdocument\.(?:getElementById|querySelector\w*|createElement|write)\b"
            ),
        ),
        (3, _rule(r"\.addEventListener\(")),
        (3, _rule(r"^export default\b")),
        (3, _rule(r"^import [\w{}*, ]+ from [\"'][^\"'\n]+[\"'];?$")),
        (3, _rule(r"\bawait fetch\(|\bJSON\.stringify\(")),
        (2, _rule(r"^(?:export )?(?:async )?function\b[ *]*\w*\((?![^)\n]*\$)")),
        (2, _rule(r"^(?:const|let|var) (?!mut )(?![^\n]*::)[\w{}\[\], ]+ = .*;$")),
        (2, _rule(r"[=!]==")),
        (1, _rule(r"\) ?=> ?\{?")),
        (1, _rule(r"\bfunction ?\(")),
        (3, _rule(r"\(req, ?res(?:, ?next)?\) ?=>")),
        (3, _rule(r"\.then\(|\bsetTimeout\(|\bsetInterval\(")),
        (3, _rule(r"^constructor ?\([^)\n]*\) ?\{")),
        (2, _rule(r"\.(?:map|filter|reduce|forEach|find)\(\(?\w+(?:, ?\w+)*\)? ?=>")),
        (3, _rule(r"^function \w+ ?\([\w, ]*\) ?\{")),
        (3, _rule(r"\.forEach\(function\b")),
    ),
    "TypeScript": (
        (
            3,
            _rule(
                r"\w\??: ?(?:string|number|boolean|void|any|unknown)(?:\[\])?"
                r" ?(?:[,)=;|{]|$)"
            ),
        ),
        (3, _rule(r"^(?:export )?type \w+(?:<[^>\n]*>)? = ")),
        (3, _rule(r"\b(?:private|public|readonly) \w+\??: ?[A-Za-z]")),
        (3, _rule(r"\b(?:const|let) [a-z]\w*: ?(?!Vec<|Option<)[A-Z][\w<>\[\]]* = ")),
        (2, _rule(r"^(?:export )?interface \w+(?:<[^>\n]*>)?[\w ,]* ?\{")),
        (3, _rule(r"\): ?(?:void|string|number|boolean|Promise<)")),
        (3, _rule(r"^(?:export )?(?:async )?function \w+ ?\([^)\n]*\w\??: ?[A-Z]")),
    ),
    "Java": (
        (3, _rule(r"^import (?:static )?javax?\.[\w.*]+;")),
        (3, _rule(r"\bSystem\.(?:out|err)\.print")),
        (3, _rule(r"\bpublic static void main ?\( ?String")),
        (3, _rule(r"^@Override\b")),
        (3, _rule(r"\bnew (?:ArrayList|HashMap|HashSet|LinkedList)<")),
        (3, _rule(r"^package [a-z]\w*(?:\.[a-z]\w*)+;")),
        (3, _rule(r"^(?:(?:private|public|protected) )?(?:static )?final [A-Za-z]")),
        (2, _rule(r"^(?:private|public|protected) (?:static )?String\b")),
        (2, _rule(r"^public (?:abstract )?(?:class|interface|enum) \w+")),
        (
            3,
            _rule(
                r"^(?:public|private|protected) (?:static )?"
                r"(?!new\b|function\b)[\w<>\[\]]+ [a-z]\w* ?\("
            ),
        ),
        (
            3,
            _rule(
                r"\b(?:IllegalArgument|IllegalState|NullPointer|IndexOutOfBounds)Exception\b"
            ),
        ),
        (3, _rule(r"\bnew Scanner\(|\.next(?:Line|Int|Double)\(\)")),
        (2, _rule(r"\.equals\(")),
        (2, _rule(r"^private (?:int|double|boolean|long|char) \w+;")),
    ),
    "C#": (
        (3, _rule(r"^using (?:static )?System(?:\.\w+)*;")),
        (3, _rule(r"\bConsole\.(?:WriteLine|Write|ReadLine)\(")),
        (5, _rule(r"\{ ?get; ?(?:(?:private |protected )?(?:set|init); ?)?\}")),
        (3, _rule(r"\bstatic (?:async )?(?:void|int|Task) Main ?\(")),
        (4, _rule(r"^namespace \w+\.[\w.]+")),  # A dot: not C++
        (3, _rule(r"\bforeach ?\( ?(?:var|[\w<>\[\]]+) \w+ in ")),
        (3, _rule(r"\basync Task\b")),
        (4, _rule(r"\.(?:Where|Select|OrderBy|ToList|ToArray|FirstOrDefault)\(")),
        (3, _rule(r"^using ?\(var \w+ = ")),
        (2, _rule(r"^(?:public|private|protected) (?:static )?(?:string|bool) \w+")),
        (
            3,
            _rule(
                r"^(?:public|private|protected|internal) (?:static )?(?:async )?"
                r"(?:void|[A-Z]\w*(?:<[\w, ]+>)?) [A-Z]\w+ ?\("
            ),
        ),
        (4, _rule(r"\bList<(?:int|string|bool|double)>")),
    ),
    "Go": (
        (3, _rule(r"^package main$")),
        (
            3,
            _rule(
                r"^func (?:\([^)\n]*\) )?\w+\((?![^)\n]*:)[^)\n]*\)(?![^\n]*->)"
                r"[^\n]*\{"
            ),
        ),
        (3, _rule(r"\bif err != nil\b")),
        (3, _rule(r"\bfmt\.[A-Z]\w*\(")),
        (3, _rule(r"\bmake\((?:chan|map|\[\])")),
        (3, _rule(r"\bgo func\b")),
        (3, _rule(r"^type \w+ (?:struct|interface) ?\{")),
        (2, _rule(r"\b\w+(?:, ?\w+)? := ")),
        (2, _rule(r"^defer \w")),
        (3, _rule(r"^for (?:\w+, ?)?\w+ := ")),
        (3, _rule(r"\bmap\[(?:string|int|rune|byte)\]\w")),
        (3, _rule(r'^import "[\w./-]+"$')),
    ),
    "Rust": (
        (3, _rule(r"^(?:pub(?:\(\w+\))? )?(?:async )?fn \w+(?:<[^>\n]*>)? ?\(")),
        (3, _rule(r"\b(?:println|format|vec|panic|assert_eq)! ?[(\[]")),
        (3, _rule(r"\blet mut \w")),
        (3, _rule(r"^use (?:std|crate|super)::")),
        (3, _rule(r"^#\[(?:derive|cfg|test)\b")),
        (3, _rule(r"^impl(?:<[^>\n]*>)? \w+")),
        (5, _rule(r"\b(?:Vec|String|HashMap|Box)::(?:new|from)\(")),
        (3, _rule(r"^pub (?:struct|enum|trait|mod) \w")),
        (3, _rule(r"\b(?:Some|Ok|Err)\(\w*\) =>")),
        (2, _rule(r"&(?:str\b|mut )")),
        (
            3,
            _rule(
                r"\blet (?:mut )?\w+: ?(?:Vec<|Option<|[iuf](?:8|16|32|64)\b|usize\b)"
            ),
        ),
        (3, _rule(r"^(?:pub )?\w+: ?(?:[iuf](?:8|16|32|64)|usize|Vec<[\w<>]+>),?$")),
        (2, _rule(r"\.collect\(\);|\.iter\(\)")),
    ),
    "PHP": (
        (3, _rule(r"\bforeach ?\( ?\$\w+(?:->\w+)? as ")),
        (3, _rule(r"\$\w+->\w")),
        (3, _rule(r"\bfunction \w+ ?\( ?&?\$\w")),
        (2, _rule(r"^\$\w+(?:\[[^\]\n]*\])? ?[.+\-]?= .*;$")),
        (2, _rule(r"\barray ?\(")),
        (1, _rule(r"^echo [$\"'].*;$")),
        (3, _rule(r"\$_(?:POST|GET|SERVER|SESSION|REQUEST|COOKIE|FILES|ENV)\b")),
        (3, _rule(r"\bmysqli_\w+\(|\bhtmlspecialchars\(")),
        (3, _rule(r"^(?:public|private|protected) (?:static )?function \w")),
        (3, _rule(r"^\$\w+\[\] ?= ")),
    ),
    "Ruby": (
        (3, _rule(r"\bdo \|\w+(?:, ?\w+)*\|")),
        (3, _rule(r"^attr_(?:accessor|reader|writer) ")),
        (3, _rule(r"^puts [\"'\w:@]")),
        (3, _rule(r"^class \w+ < [A-Z]")),
        (3, _rule(r"\.each(?:_with_index)?(?: do\b| ?\{ ?\|)")),
        (2, _rule(r"^def (?:self\.)?\w+[?!]?(?:\([^:\n]*\))?$")),
        (2, _rule(r"^require(?:_relative)? [\"'][\w/.-]+[\"']$")),
        (2, _rule(r"#\{\w")),
        (2, _rule(r"^@\w+ = ")),
        (1, _rule(r"^end$")),
        (3, _rule(r"\.(?:map|select|reject|each|times|sort_by|inject) ?\{ ?\|")),
    ),
    "SQL": (
        (
            3,
            _rule(
                r"^SELECT (?:DISTINCT )?(?:\*|[\w.]+(?:\([^)\n]*\))?(?: AS \w+)?"
                r"(?:, ?[\w.*]+(?:\([^)\n]*\))?(?: AS \w+)?)*)\s+FROM [\w.\"`\[\]]+"
            ),
        ),
        (
            3,
            _rule(
                r"^select (?:distinct )?[\w.*(), ]{1,200}\s+from \w[\w.]*[^\n]*"
                r"(?:;|\n(?:where|join|group by|order by|left join|inner join)\b)",
                re.IGNORECASE,
            ),
        ),
        (
            3,
            _rule(
                r"^(?:INSERT INTO|DELETE FROM|ALTER TABLE|DROP TABLE"
                r"|CREATE (?:OR REPLACE )?(?:TABLE|VIEW|INDEX|DATABASE|PROCEDURE"
                r"|TRIGGER|SCHEMA|FUNCTION))\b[^\n]*(?:\(|;|\bVALUES\b|\bWHERE\b"
                r"|\bADD\b|\n(?:VALUES|WHERE|ADD)\b)",
                re.IGNORECASE,
            ),
        ),
        (3, _rule(r"^UPDATE [\w.]+\s+SET \w+ ?=", re.IGNORECASE)),
        (2, _rule(r"\b(?:PRIMARY KEY|FOREIGN KEY|VARCHAR ?\(|NOT NULL)")),
        (2, _rule(r"^(?:WHERE|GROUP BY|ORDER BY|LEFT JOIN|INNER JOIN|HAVING) ")),
    ),
    "Shell": (
        (
            3,
            _rule(
                r"^(?:\$ )?(?:sudo )?"
                r"(?:apt(?:-get)? (?:-y )?(?:install|update|upgrade)\b"
                r"|(?:yum|dnf|brew|apk) (?:install|add)\b|pip3? install\b"
                r"|npm (?:install|run|start|ci|i)\b|yarn (?:add|install)\b"
                r"|git (?:clone|commit|push|pull|checkout|add|status|init|merge)\b"
                r"|docker (?:run|build|pull|push|compose|ps|exec)\b"
                r"|kubectl (?:get|apply|describe|logs|delete)\b"
                r"|cargo (?:build|run|test)\b|uv (?:run|sync|pip)\b"
                r"|mkdir -p |chmod [0-7+x]|curl -\w|wget http|tar -?[xcz]\w*f )"
            ),
        ),
        (3, _rule(r"\| ?(?:grep|sort|uniq|awk|sed|head|tail|wc|xargs)\b(?! ?\|)")),
        (3, _rule(r"^(?:if \[\[? .*; ?then|for \w+ in .*; ?do|while .*; ?do)$")),
        (3, _rule(r"^export [A-Z_]+=")),
        (3, _rule(r"^set -[euxo]+(?: pipefail)?$")),
        (3, _rule(r"^\$ (?:cd|ls|cat|echo|rm|cp|mv|make|python3?|node|go|ssh)\b")),
        (1, _rule(r"^(?:fi|done|esac)$")),
        (1, _rule(r"\$\{?[A-Z_]{2,}\}?")),
        (3, _rule(r"^(?:\$ )?ls -[a-zA-Z]+\b")),
        (3, _rule(r'^echo "?\$\{?[A-Z_]+\b(?![^\n]*;$)')),
        (3, _rule(r"^cd [~./][\w./-]*(?: && |$)")),
    ),
    "R": (
        (3, _rule(r"^library\([\w.]+\)$")),
        (3, _rule(r"\b(?:ggplot|data\.frame|paste0|sapply|lapply|read\.csv)\(")),
        (3, _rule(r"%>%")),
        (3, _rule(r"<- ?(?:function|c|seq|rep|matrix|list)\(")),
        (2, _rule(r"^[\w.]+ <- \S")),
        (3, _rule(r"\b(?:lm|glm|aov|boxplot|plot)\(\w+ ?~")),
        (3, _rule(r"^for ?\(\w+ in \d+:\w+\)")),
        (1, _rule(r"\b[a-z]\w*\$[a-z]\w*\b")),
        (3, _rule(r"\b(?:hist|summary|mean|sd|median)\(\w+\$\w")),
    ),
    "Kotlin": (
        (
            3,
            _rule(
                r"^(?:(?:private|override|suspend|internal|public) )*"
                r"fun (?:<[^>\n]*> )?(?:\w+\.)?\w+ ?\("
            ),
        ),
        (3, _rule(r"^data class \w+ ?\(")),
        (
            3,
            _rule(
                r"\b(?:listOf|mapOf|setOf|mutableListOf|mutableMapOf) ?(?:<[^>\n]*>)?\("
            ),
        ),
        (3, _rule(r"^companion object\b")),
        (3, _rule(r"^import (?:kotlinx?|android)\.")),
        (2, _rule(r"^(?:private )?val \w+(?: ?: ?[\w<>?]+)? ?= ")),
        (1, _rule(r"\bprintln\(")),
        (3, _rule(r"^when ?(?:\([^)\n]*\))? ?\{$")),
        (2, _rule(r"\bfor ?\(\w+ in \w+ ?\.\. ?\w+")),
        (3, _rule(r"^sealed (?:class|interface) \w")),
    ),
    "Swift": (
        (3, _rule(r"^import (?:UIKit|Foundation|SwiftUI|Cocoa|AppKit|Combine)$")),
        (
            3,
            _rule(
                r"^(?:(?:private|public|static|mutating|@objc) )*"
                r"func \w+(?:<[^>\n]*>)?\((?:_ )?\w+(?: \w+)?: "
            ),
        ),
        (3, _rule(r"^override func \w")),
        (3, _rule(r"\b(?:guard let|if let) \w+ = ")),
        (3, _rule(r"\\\(\w[\w.]*\)")),
        (3, _rule(r"^@(?:State|Binding|Published|IBOutlet|IBAction|main struct)\b")),
        (3, _rule(r"\bsome View\b|^struct \w+ ?: ?View\b")),
        (2, _rule(r"^(?:var|let) \w+ ?: ?\[?[A-Z]\w*\]?\??(?: ?=|$)")),
        (3, _rule(r"^init ?\([^)\n]*: [A-Z]\w*")),
        (3, _rule(r"\bsuper\.init\(")),
        (3, _rule(r"^for \w+ in \w+\.\.[.<] ?\w")),
    ),
}

# C and C++ read alike: C++ is named by what only it has, C by what both have
# where nothing of C++ is there.
_CPP_SIGNS = (
    _rule(
        r"^#include ?<(?:iostream|vector|string|map|set|algorithm|memory|queue|stack"
        r"|unordered_map|fstream|sstream)>"
    ),
    _rule(r"\bstd::\w"),
    _rule(r"\bcout ?<<|\bcin ?>>"),
    _rule(r"^using namespace \w+;"),
    _rule(r"^template ?<"),
    _rule(r"^(?:public|private|protected):$"),
    _rule(r"\bnullptr\b"),
    _rule(r"\bvector<\w"),
)
_C_SIGNS = (
    _rule(r"^#include ?<(?:stdio|stdlib|string|math|unistd|stdint|stdbool|ctype)\.h>"),
    _rule(r"(?<![.\w>])f?(?:printf|scanf) ?\([\"a-z]"),
    _rule(r"\b(?:malloc|calloc|realloc) ?\("),
    _rule(r"\bsizeof ?\("),
    _rule(r"\bstruct \w+ ?\*"),
    _rule(r"^typedef struct\b"),
    _rule(r"^FILE ?\*\w"),
    _rule(r"^(?:static )?void \w+ ?\((?:int|char|float|double) \*"),
)

_CSS_SELECTOR = _rule(
    r"^(?!(?:interface|type|class|struct|enum|function|export|if|for|while|switch"
    r"|public|private|impl|fn|func|def)\b)"
    r"(?:@media[^{\n]*|(?:[.#:*\[][A-Za-z\]]?|[a-z*])[^{};=()\n]{0,100})\{"
)
_CSS_PROPERTY = _rule(
    r"(?:^|[{;] ?)(?:color|background(?:-\w+)?|margin(?:-\w+)?|padding(?:-\w+)?"
    r"|font(?:-\w+)?|display|(?:max-|min-)?(?:width|height)|border(?:-\w+)?|position"
    r"|text-\w+|flex(?:-\w+)?|grid(?:-\w+)?|line-height|opacity|z-index|overflow"
    r"|cursor|box-shadow|transition|align-items|justify-content|gap|float|transform"
    r"|--[\w-]+)"
    r" ?: ?(?!(?:string|number|boolean)\b)[^;{}\n]+(?=[;}]|$)"
)


def _is_log(lines: list[str], text: str) -> bool:
    if _TRACE.search(text):
        return True
    return 2 * sum(_LOG_LINE.match(line) is not None for line in lines) >= len(lines)


def _in_words(lines: list[str]) -> bool:
    """Whether half of the lines are sentences in words, as in the steps of a
    method written for a person."""
    body = [line for line in lines if not line.startswith(_COMMENT)]
    plain = sum(_WORDS_ONLY.match(line) is not None for line in body)
    return plain >= 2 and 2 * plain >= len(body)


def _is_other(text: str) -> bool:
    """Whether ``text`` is pseudo-code or of a language with no name here."""
    return (
        any(rule.search(text) for rule in (*_PSEUDO, *_OTHERS))
        or all(rule.search(text) for rule in _DOCKER)
        or all(rule.search(text) for rule in _DART)
        or all(rule.search(text) for rule in _SECTIONS)
    )


def _is_json(text: str) -> bool:
    if not text.startswith(("{", "[")):
        return False
    try:
        held: object = json.loads(text)
    except (ValueError, RecursionError):
        # Cut off, or a sign misread.
        return len(_JSON_KEY.findall(text)) >= 2 and not any(
            word in text for word in ("=", "True", "False", "None", "//")
        )
    if isinstance(held, list):
        return "{" in text
    return bool(held)


def _is_yaml(lines: list[str]) -> bool:
    """Keys that start with a small letter, and something that only a file of
    settings has: a list of items, a document mark, keys with keys under them or
    values of yes and no. A form's labels start with a capital."""
    body = [line for line in lines if not line.startswith("#") and line != "---"]
    keys = [line for line in body if _YAML_KEY.match(line)]
    items = [line for line in body if _YAML_ITEM.match(line)]
    held = len(set(keys) | set(items))
    few = len(keys) < 3 and (len(keys) < 2 or len(items) < 2)
    if few or 10 * held < 9 * len(set(body)):
        return False
    values = [line.partition(":")[2].strip() for line in keys]
    return (
        lines[0] == "---"
        or bool(items)
        or "" in values
        or sum(value.lower() in _YAML_WORDS for value in values) >= 2
    )


def _html(text: str) -> bool | None:
    """Whether ``text`` is HTML; ``None`` where it is a table as a reader writes
    one, which says nothing of a language."""
    if not text.startswith("<"):
        return False
    if text[:15].lower() == "<!doctype html>":
        return True
    tags = [(closing, name.lower()) for closing, name in _TAG.findall(text)]
    names = {name for _, name in tags}
    if names and names <= _TABLE_TAGS:
        return None
    closed = any(closing for closing, _ in tags)
    return closed and (len(names) >= 2 or "=" in text)


def _scores(lines: list[str], text: str) -> Counter[str]:
    scores: Counter[str] = Counter()
    for language, signs in _SIGNS.items():
        scores[language] = sum(weight for weight, rule in signs if rule.search(text))
    # TypeScript is JavaScript with types, and only the types tell it apart.
    if scores["TypeScript"]:
        scores["TypeScript"] += scores.pop("JavaScript", 0)
    if cpp := sum(3 for rule in _CPP_SIGNS if rule.search(text)):
        scores["C++"] = cpp
    else:
        scores["C"] = sum(3 for rule in _C_SIGNS if rule.search(text))
    properties = len(_CSS_PROPERTY.findall(text))
    if properties and _CSS_SELECTOR.search(text):
        scores["CSS"] = 4
    elif properties >= 3 and all(line.endswith(";") for line in lines):
        scores["CSS"] = 3
    if _is_yaml(lines):
        scores["YAML"] = 3
    return scores


def language_of(code: str) -> str | None:
    """The name, of ``LANGUAGES``, of the language ``code`` is in; ``None`` where
    none is certain."""
    plain = unicodedata.normalize("NFKC", code[:_MAX_CHARACTERS]).translate(_QUOTES)
    lines = [line.strip()[:_MAX_LINE] for line in plain.splitlines() if line.strip()]
    if not lines:
        return None
    text = "\n".join(lines)
    if shebang := _SHEBANG.match(text):
        return _SHEBANGS[shebang[1]]
    if text.startswith("<?php"):
        return "PHP"
    if _is_log(lines, text) or _in_words(lines) or _is_other(text):
        return None
    if _is_json(text):
        return "JSON"
    markup = _html(text)
    if markup is None:
        return None
    if markup:
        return "HTML"
    ranked = _scores(lines, text).most_common(2)
    language, score = ranked[0]
    runner_up = ranked[1][1] if len(ranked) > 1 else 0
    if score < _ENOUGH or score - runner_up < _CLEAR:
        return None
    return language
