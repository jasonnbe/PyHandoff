from pyhandoff.theme import console


print("==========================================")
print("          PyHandoff Color Test")
print("==========================================")
print()

console.print(
    "    ● GREEN   - Project Structure",
    style="structure"
)

console.print(
    "    ● ORANGE  - Warning",
    style="warning"
)

console.print(
    "    ● RED     - Error",
    style="error"
)

console.print(
    "    ● WHITE   - Details",
    style="normal"
)

console.print(
    "    ● BLUE    - Inspection",
    style="inspection"
)

console.print(
    "    ● YELLOW  - Rule ID",
    style="rule"
)

console.print(
    "    ● PURPLE  - Summary",
    style="summary"
)

console.print(
    "    ● GRAY    - Secondary Information",
    style="muted"
)

print()
print("==========================================")

print("Color System:", console.color_system)
print("Is Terminal:", console.is_terminal)
print("No Color:", console.no_color)

print("==========================================")
print()

# Native ANSI color test
print("\033[31mANSI RED TEST\033[0m")
print("\033[32mANSI GREEN TEST\033[0m")
print("\033[34mANSI BLUE TEST\033[0m")