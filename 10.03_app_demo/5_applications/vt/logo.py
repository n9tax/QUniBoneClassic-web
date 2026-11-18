"""The N9TAX LABS logo as ASCII art, built letter by letter."""

N = ["#######_",
     "##    ##",
     "##    ##",
     "##    ##",
     "##    ##"]
NINE = ["_######_",
        "##    ##",
        "'#######",
        "      ##",
        "#######'"]
T = ["########",
     "   ##   ",
     "   ##   ",
     "   ##   ",
     "   ##   "]
A = ["    ##    ",
     "   ####   ",
     "  ##\\/##  ",
     " ##/\\/\\## ",
     "##      ##"]
X = ["###   ###",
     " ### ### ",
     "  #####  ",
     " ### ### ",
     "###   ###"]

BAR = ["  ." + "_" * 24 + ".",
       " /[______]########[______]/",
       "/" + "_" * 24 + "/"]
L = ["   ##", "  ## ", " ####"]
LA = ["  /\\  ", " /__\\ ", "/    \\"]
B = [" ###.", " ##_>", "###' "]
S = [" .###", " '##.", "###' "]


def build():
    top = ["  ".join(g[r] for g in (N, NINE, T, A, X)) for r in range(5)]
    labs = [" ".join(g[r] for g in (L, LA, B, S)) for r in range(3)]
    bottom = [b.ljust(28) + l for b, l in zip(BAR, labs)]
    lines = [x.rstrip() for x in top + [""] + bottom]
    w = max(len(x) for x in lines)
    return [x.ljust(w) for x in lines]


if __name__ == "__main__":
    for ln in build():
        print("|" + ln + "|")
