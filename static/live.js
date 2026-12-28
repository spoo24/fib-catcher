// Sends the player's voice to the server as they talk, and gets the words back.

const LIVE_WAIT_MS = 5000;  // how long to wait for the final words

class Live {
  constructor(url, onPartial) {
    this.waiting = [];  // sound recorded before the connection opened
    this.socket = new WebSocket(location.origin.replace(/^http/, "ws") + url);
    this.socket.onopen = () => {
      this.waiting.forEach((item) => this.socket.send(item));
      this.waiting = [];
    };
    // Becomes the final answer, or null if the live connection fails.
    this.answer = new Promise((resolve) => {
      this.socket.onmessage = (event) => {
        const data = JSON.parse(event.data);
        if ("partial" in data) onPartial(data.partial);
        else resolve(data);
      };
      this.socket.onclose = () => resolve(null);
    });
  }

  send(item) {
    if (this.socket.readyState === WebSocket.CONNECTING) this.waiting.push(item);
    else if (this.socket.readyState === WebSocket.OPEN) this.socket.send(item);
  }

  // Says the player paused. The server answers now if they clearly agreed.
  pause() {
    this.send("pause");
  }

  // Says the player has finished, and waits for the answer.
  async finish() {
    this.send("end");
    const timeout = new Promise((resolve) => setTimeout(() => resolve(null), LIVE_WAIT_MS));
    const answer = await Promise.race([this.answer, timeout]);
    this.close();
    return answer;
  }

  close() {
    this.socket.onmessage = null;
    this.socket.close();
  }
}
