/** Some uploaded filenames are content hashes. Keep paths for operations and inspection. */
export function materialName(path: string, index: number, kind: string) {
  return /(?:^|\/)[a-f0-9]{32,64}(?:\.\w+)?$/i.test(path) ? kind + " " + (index + 1) : path;
}
