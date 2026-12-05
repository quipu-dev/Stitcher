export class Box {
  constructor(public value: number) {}

  get doubled(): number {
    return this.value * 2;
  }
}
