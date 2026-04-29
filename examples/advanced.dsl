fn add(a: int, b: int): int {
  return a + b;
}

fn is_even(n: int): bool {
  return (n / 2) * 2 == n;
}

fn show(value: int): void {
  print(value);
  return;
}

let total: int = 0;
let i: int = 0;

while (i < 6) {
  i = i + 1;

  if (i == 3) {
    continue;
  }

  if (i == 6) {
    break;
  }

  total = add(total, i);
}

show(total);
print(is_even(total));
