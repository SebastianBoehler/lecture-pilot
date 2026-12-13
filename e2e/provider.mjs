import { createServer } from "node:http";

// Home needs no inference. Fail any unexpected model request locally.
createServer((request, response) => {
  response.writeHead(request.method === "GET" && request.url === "/" ? 200 : 501);
  response.end();
}).listen(15174, "127.0.0.1");
