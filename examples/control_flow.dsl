let sum = 0;
let i = 0;

while (i < 5) {
  if (i == 2) {
    sum = sum + 10;
  } else {
    sum = sum + i;
  }

  i = i + 1;
}

print(sum);
