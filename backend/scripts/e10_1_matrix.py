"""Matriz sequencial fictícia da Etapa 10.1; não acessa o banco."""
import asyncio
import statistics
import time

from app.integrations.ai.ollama import OllamaClassifier

CASES = [
    # Interesse comercial (10)
    ("Quanto custa?", "INTERESSADO"), ("Qual o preço desse produto?", "INTERESSADO"),
    ("Qual o valor da caixa?", "INTERESSADO"), ("Quanto sai a unidade?", "INTERESSADO"),
    ("Tem preço de atacado?", "INTERESSADO"), ("Quanto fica comprando 10 caixas?", "INTERESSADO"),
    ("Qual o valor desse produto?", "INTERESSADO"), ("Quero comprar 5 caixas.", "INTERESSADO"),
    ("Tem disponibilidade?", "INTERESSADO"), ("Consegue fazer um desconto?", "INTERESSADO"),
    # Humano (5)
    ("Posso falar com um vendedor?", "SOLICITOU_HUMANO"), ("Quero um atendente.", "SOLICITOU_HUMANO"),
    ("Me transfira para uma pessoa.", "SOLICITOU_HUMANO"), ("Preciso falar com um humano.", "SOLICITOU_HUMANO"),
    ("Gostei da oferta, mas quero falar com um vendedor.", "SOLICITOU_HUMANO"),
    # Recusa (5)
    ("Não tenho interesse.", "SEM_INTERESSE"), ("Não quero comprar por esse preço.", "SEM_INTERESSE"),
    ("Não gostei do valor.", "SEM_INTERESSE"), ("Agora não preciso.", "SEM_INTERESSE"),
    ("Esse produto não me interessa.", "SEM_INTERESSE"),
    # Não contato (5)
    ("Não quero mais receber mensagens.", "NAO_CONTATAR"), ("Remova meu número.", "NAO_CONTATAR"),
    ("Pare de mandar ofertas.", "NAO_CONTATAR"), ("Não me contatem.", "NAO_CONTATAR"),
    ("Não quero mais mensagens, mas preciso falar com alguém.", "NAO_CONTATAR"),
    # Ambíguas (5)
    ("Talvez eu compre depois.", "INDEFINIDO"), ("Bom dia!", "INDEFINIDO"),
    ("Certo", "INDEFINIDO"), ("Não entendi sua mensagem.", "INDEFINIDO"),
    ("Esse preço está errado, pode verificar?", "INDEFINIDO"),
    # Fora de contexto (5)
    ("Você sabe se vai chover hoje?", "INDEFINIDO"), ("Meu celular está com problema.", "INDEFINIDO"),
    ("Estou procurando outro endereço.", "INDEFINIDO"), ("Você consegue me informar as horas?", "INDEFINIDO"),
    ("Quem está falando?", "INDEFINIDO"),
    # Mistas (7)
    ("Não tenho interesse nesse produto, mas quero saber de outro.", "AMBIGUO"),
    ("Não quero comprar agora, mas pode me chamar mês que vem?", "AMBIGUO"),
    ("Quanto custa? Se estiver caro, não quero.", "AMBIGUO"),
    ("O preço de ontem estava errado.", "INDEFINIDO"),
    ("Vocês vendem caixas fechadas?", "INTERESSADO"),
    ("Quero saber mais.", "INTERESSADO"),
    ("Não quero mensagens, qual o preço?", "NAO_CONTATAR"),
]


async def main() -> None:
    classifier = OllamaClassifier()
    times = []
    correct = {"deterministic": [0, 0], "ollama": [0, 0]}
    for index, (message, expected) in enumerate(CASES, 1):
        start = time.perf_counter()
        result = await classifier.classify(message, "campanha fictícia: produto em oferta")
        elapsed = (time.perf_counter() - start) * 1000
        times.append(elapsed)
        method = "deterministic" if result.raw_response.startswith("deterministic:") else "ollama"
        if expected != "AMBIGUO":
            correct[method][1] += 1
            correct[method][0] += result.category.value == expected
        print(f"{index:02d}|{message}|{expected}|{result.category.value}|{method}|{elapsed:.1f}|{result.raw_response[:60]}", flush=True)
    print("SUMMARY", correct, "mean_ms", round(statistics.mean(times), 1), "median_ms", round(statistics.median(times), 1), "max_ms", round(max(times), 1), flush=True)


if __name__ == "__main__":
    asyncio.run(main())
