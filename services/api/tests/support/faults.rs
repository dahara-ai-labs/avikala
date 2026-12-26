//! Fails a submission's writes in ways that a server cannot be told to: a
//! stand-in for the job store's server, and a relay to a real one that loses a
//! reply.

use std::sync::{Arc, Mutex};

use tokio::io::{AsyncBufReadExt, AsyncReadExt, AsyncWriteExt, BufReader};
use tokio::net::{TcpListener, TcpStream};

/// How the stand-in fails a submission.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Fault {
    /// It takes the document's write and closes the connection.
    DocumentReplyLost,
    /// It takes the job's transaction and closes the connection.
    TransactionReplyLost,
    /// A command of the transaction fails as it runs, and the others are done.
    CommandFailed,
    /// A command of the transaction is refused as it is queued, so none runs.
    TransactionRefused,
    /// Every command is queued, and then `EXEC` itself is refused, so none runs.
    ExecRefused,
    /// `MULTI` itself is refused, so each command after it runs on its own.
    MultiRefused,
    /// Both `MULTI` and `EXEC` are refused, so each command between them runs
    /// on its own, and `EXEC` says that a transaction was discarded.
    MultiAndExecRefused,
}

/// A server that answers what a submission asks of the job store, with `fault`.
pub struct StandIn {
    url: String,
    received: Arc<Mutex<Vec<String>>>,
}

impl StandIn {
    pub async fn start(fault: Fault) -> Self {
        let (listener, url) = listen().await;
        let received = Arc::<Mutex<Vec<String>>>::default();
        let kept = Arc::clone(&received);
        tokio::spawn(async move {
            loop {
                let (stream, _) = listener.accept().await.unwrap();
                tokio::spawn(answer(stream, fault, Arc::clone(&kept)));
            }
        });
        Self { url, received }
    }

    pub fn url(&self) -> &str {
        &self.url
    }

    /// How many times `command` has arrived, on any connection.
    pub fn received(&self, command: &str) -> usize {
        let received = self.received.lock().unwrap();
        received.iter().filter(|name| *name == command).count()
    }
}

async fn listen() -> (TcpListener, String) {
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let url = format!("redis://{}", listener.local_addr().unwrap());
    (listener, url)
}

/// Answer the commands of one connection, until it closes or `fault` closes it.
async fn answer(stream: TcpStream, fault: Fault, received: Arc<Mutex<Vec<String>>>) {
    let mut stream = BufReader::new(stream);
    let mut in_transaction = false;
    while let Some(command) = read_command(&mut stream).await {
        let name = String::from_utf8_lossy(&command[0]).to_uppercase();
        received.lock().unwrap().push(name.clone());
        let reply = match name.as_str() {
            "SET" if fault == Fault::DocumentReplyLost => return,
            "MULTI" if matches!(fault, Fault::MultiRefused | Fault::MultiAndExecRefused) => {
                "-NOPERM User api has no permissions to run the 'multi' command\r\n".to_owned()
            }
            "MULTI" => {
                in_transaction = true;
                "+OK\r\n".to_owned()
            }
            "EXEC" => match fault {
                Fault::TransactionReplyLost => return,
                Fault::CommandFailed => "*3\r\n:4\r\n:1\r\n-WRONGTYPE Operation against a key \
                                         holding the wrong kind of value\r\n"
                    .to_owned(),
                Fault::ExecRefused => "-EXECABORT Transaction discarded because of: OOM command \
                                       not allowed when used memory > 'maxmemory'.\r\n"
                    .to_owned(),
                Fault::MultiRefused => "-ERR EXEC without MULTI\r\n".to_owned(),
                Fault::MultiAndExecRefused => "-EXECABORT Transaction discarded because of: \
                                               NOPERM User api has no permissions to run the \
                                               'exec' command\r\n"
                    .to_owned(),
                _ => "-EXECABORT Transaction discarded because of previous errors.\r\n".to_owned(),
            },
            "HSET" if fault == Fault::TransactionRefused => {
                "-OOM command not allowed when used memory > 'maxmemory'.\r\n".to_owned()
            }
            _ if in_transaction => "+QUEUED\r\n".to_owned(),
            // Outside a transaction, the job's commands run as they come.
            "HSET" => ":4\r\n".to_owned(),
            "EXPIRE" => ":1\r\n".to_owned(),
            "XADD" => bulk("1-0"),
            "XLEN" => ":0\r\n".to_owned(),
            "INFO" => bulk("used_memory:1\r\nmaxmemory:0\r\n"),
            // A pooled connection is checked with a `PING` that it must echo.
            "PING" => command.get(1).map_or_else(
                || "+PONG\r\n".to_owned(),
                |echo| bulk(&String::from_utf8_lossy(echo)),
            ),
            _ => "+OK\r\n".to_owned(),
        };
        if stream.write_all(reply.as_bytes()).await.is_err() {
            return;
        }
    }
}

fn bulk(text: &str) -> String {
    format!("${}\r\n{text}\r\n", text.len())
}

/// One command, an array of bulk strings, or `None` at the end of the stream.
async fn read_command(stream: &mut BufReader<TcpStream>) -> Option<Vec<Vec<u8>>> {
    let count = read_length(stream, '*').await?;
    let mut command = Vec::with_capacity(count);
    for _ in 0..count {
        let length = read_length(stream, '$').await?;
        let mut argument = vec![0; length + 2];
        stream.read_exact(&mut argument).await.ok()?;
        argument.truncate(length);
        command.push(argument);
    }
    Some(command)
}

async fn read_length(stream: &mut BufReader<TcpStream>, kind: char) -> Option<usize> {
    let mut line = String::new();
    stream.read_line(&mut line).await.ok()?;
    line.trim_end().strip_prefix(kind)?.parse().ok()
}

/// The URL of a relay to the server at `url` that closes a connection in place
/// of passing on the reply to a transaction, once the server has run it.
pub async fn losing_the_transaction_s_reply(url: &str) -> String {
    let server = url.strip_prefix("redis://").unwrap().to_owned();
    let (listener, relay) = listen().await;
    tokio::spawn(async move {
        loop {
            let (client, _) = listener.accept().await.unwrap();
            let server = TcpStream::connect(&server).await.unwrap();
            tokio::spawn(relay_until_the_transaction_ran(client, server));
        }
    });
    relay
}

async fn relay_until_the_transaction_ran(mut client: TcpStream, mut server: TcpStream) {
    let (mut from_client, mut from_server) = (vec![0; 1 << 16], vec![0; 1 << 16]);
    // The end of what the client has sent, and the server's replies once it
    // has sent `EXEC`.
    let (mut sent, mut replies) = (Vec::new(), Vec::new());
    let mut transaction_sent = false;
    loop {
        tokio::select! {
            read = client.read(&mut from_client) => {
                let Ok(length @ 1..) = read else { return };
                sent.extend_from_slice(&from_client[..length]);
                transaction_sent |= contains(&sent, b"$4\r\nEXEC\r\n");
                sent.drain(..sent.len().saturating_sub(16));
                if server.write_all(&from_client[..length]).await.is_err() {
                    return;
                }
            }
            read = server.read(&mut from_server) => {
                let Ok(length @ 1..) = read else { return };
                if transaction_sent {
                    replies.extend_from_slice(&from_server[..length]);
                    // The reply to `EXEC`, of its three commands.
                    if contains(&replies, b"*3\r\n") {
                        return;
                    }
                } else if client.write_all(&from_server[..length]).await.is_err() {
                    return;
                }
            }
        }
    }
}

fn contains(bytes: &[u8], wanted: &[u8]) -> bool {
    bytes.windows(wanted.len()).any(|window| window == wanted)
}
