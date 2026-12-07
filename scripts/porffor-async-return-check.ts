class Registry {
  async listAll(): Promise<Array<{ id: string }>> {
    await Promise.resolve();
    return [{ id: "retained" }];
  }
  async list(): Promise<Array<{ id: string }>> {
    return this.listAll();
  }
}
const list = await new Registry().list();
if (list.length !== 1 || list[0]?.id !== "retained") throw new Error("Async result was corrupted");
console.log("Typed async forwarding preserved the promise result");
