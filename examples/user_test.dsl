let a = 3;
let total = 0;

while (a > 0) {
  if (a == 2) {
    total = total + 5;
  } else {
    total = total + a;
  }

  a = a - 1;
}

print(total);
