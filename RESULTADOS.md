# Resultados da matriz de experimentos (F5)

Relatório da tarefa T-23. Mede o agente de extração (C7) contra o gabarito prata (D-27) nas 10 células da matriz: Qwen3 4B e Qwen3 14B, ambos em GGUF Q4_K_M, cada um nos cinco níveis de harness da seção 9 do `SPEC.md`.

- **Gabarito:** prata, com 254 pares (235 do cadastro nacional e 19 da conferência na lei), extrato da NFS-e de 03/09/2026.
- **Fotografias:** as mesmas em todas as células, com 600 pares município × subitem por execução.
- **Intervalos:** 95%, por bootstrap de percentil com 1.000 reamostragens dos pares e semente 42. As diferenças usam bootstrap pareado nos mesmos pares.
- **Rodada:** de 02/12/2026 a 04/12/2026, numa só máquina, com o llama-swap local.

## Execuções

| Execução | Modelo | Nível | Pares com achado |
|---|---|---|---|
| 11 | 4B | 0 · resposta livre | 600 |
| 12 | 4B | 1 · gramática | 600 |
| 13 | 4B | 2 · mais evidência literal | 600 |
| 16 | 4B | 3 · mais autoconsistência | 600 |
| 10 | 4B | 4 · mais refinamento | 600 |
| 14 | 14B | 0 | 600 |
| 15 | 14B | 1 | 600 |
| 8 | 14B | 2 | 600 |
| 17 | 14B | 3 | 600 |
| 18 | 14B | 4 | 600 |

A execução 10 começou como piloto e foi completada pela matriz. As execuções 9 (piloto incompleto) e as anteriores à 8 ficam fora da comparação.

## Métricas por célula

Acurácia e cobertura dividem pelos 254 pares do gabarito. Precisão e evidência válida dividem pelas alíquotas entregues (o n da coluna).

| Modelo | Nível | Acurácia | Cobertura | Precisão | Evidência válida | n entregues |
|---|---|---|---|---|---|---|
| 4B | 0 | 65,0% [59,1; 70,5] | 97,2% [94,9; 99,2] | 66,8% [60,8; 72,6] | 56,3% [50,0; 62,5] | 247 |
| 4B | 1 | 63,8% [57,5; 69,7] | 99,6% [98,8; 100,0] | 64,0% [57,7; 70,0] | 32,4% [26,5; 38,1] | 253 |
| 4B | 2 | 15,7% [11,4; 20,5] | 19,3% [14,6; 24,0] | 81,6% [71,2; 92,7] | 100,0% | 49 |
| 4B | 3 | 18,5% [13,8; 23,6] | 24,8% [19,7; 29,9] | 74,6% [64,4; 85,5] | 100,0% | 63 |
| 4B | 4 | 25,2% [20,1; 30,3] | 34,3% [28,3; 40,2] | 73,6% [64,6; 82,4] | 100,0% | 87 |
| 14B | 0 | 55,1% [48,8; 61,0] | 68,5% [62,6; 74,0] | 80,5% [74,5; 86,1] | 79,9% [73,7; 85,8] | 174 |
| 14B | 1 | 59,8% [53,5; 65,7] | 75,2% [70,1; 80,7] | 79,6% [74,0; 85,1] | 80,1% [74,1; 85,4] | 191 |
| 14B | 2 | 36,6% [30,3; 42,1] | 44,1% [38,2; 50,4] | 83,0% [75,4; 89,7] | 100,0% | 112 |
| 14B | 3 | 42,9% [36,6; 49,2] | 51,6% [45,3; 57,5] | 83,2% [76,1; 89,6] | 100,0% | 131 |
| 14B | 4 | 43,3% [37,4; 49,2] | 52,0% [45,7; 58,3] | 83,3% [76,4; 89,5] | 100,0% | 132 |

- **Recuperação nos candidatos:** 100% em todas as células (n = 140 pares em que alguma execução achou um trecho com a alíquota certa). O índice não é o gargalo.
- **Abstenção correta:** não medida. O gabarito prata não diz quais pares não têm alíquota na lei; medir exige gabarito ouro ou validação na tela.

## Comparações pareadas

### 14B menos 4B, no mesmo nível

| Nível | Acurácia | Cobertura |
|---|---|---|
| 0 | −9,8 pontos [−15,0; −5,1] | −28,7 pontos [−34,6; −22,8] |
| 1 | −3,9 pontos [−9,8; +1,6] | −24,4 pontos [−29,9; −18,9] |
| 2 | +20,9 pontos [+13,8; +26,8] | +24,8 pontos [+17,7; +31,9] |
| 3 | +24,4 pontos [+17,7; +30,3] | +26,8 pontos [+19,3; +33,5] |
| 4 | +18,1 pontos [+11,8; +24,0] | +17,7 pontos [+11,0; +24,0] |

### Cada nível contra o anterior, no mesmo modelo

| Passo | 4B · acurácia | 4B · cobertura | 14B · acurácia | 14B · cobertura |
|---|---|---|---|---|
| 0 → 1 (gramática) | −1,2 [−4,3; +2,4] | +2,4 [+0,4; +4,7] | +4,7 [+1,6; +8,3] | +6,7 [+3,1; +10,2] |
| 1 → 2 (evidência literal) | −48,0 [−53,9; −41,7] | −80,3 [−85,0; −75,6] | −23,2 [−28,3; −18,1] | −31,1 [−37,0; −25,6] |
| 2 → 3 (autoconsistência) | +2,8 [−0,0; +5,9] | +5,5 [+2,0; +9,4] | +6,3 [+2,8; +10,2] | +7,5 [+3,5; +11,4] |
| 3 → 4 (refinamento) | +6,7 [+3,1; +10,6] | +9,4 [+5,5; +13,4] | +0,4 [−1,2; +2,4] | +0,4 [−1,6; +2,8] |

Diferenças em pontos percentuais, com intervalo de 95%. Os extremos: 4B nível 4 menos 4B nível 0 dá −39,8 pontos de acurácia [−46,1; −34,3]; 14B nível 4 menos 14B nível 0 dá −11,8 [−16,9; −6,7].

## Leitura

1. **Sem conferência, o 4B parece melhor do que é.** Nos níveis 0 e 1 ele responde quase todos os pares e acerta uns 65%, mais que o 14B. Mas só 56% e 32% das evidências que ele cita aparecem no trecho. O 14B responde menos e cita certo em 80% das vezes. A acurácia alta do 4B sem harness vem de respostas que ninguém consegue auditar.
2. **A conferência literal da evidência é o passo que mais pesa.** Do nível 1 para o 2, o 4B entrega 49 alíquotas em vez de 253 e o 14B 112 em vez de 191. A precisão sobe (64% → 82% no 4B), mas a acurácia cai muito mais do que a precisão sobe. Como os níveis 1 e 2 pedem a mesma coisa ao modelo (temperatura 0, mesma semente) e só muda o que é entregue, a queda vem quase toda de respostas certas cuja evidência não passou na conferência: o 4B acertava 162 pares no nível 1 e entrega 40 no nível 2. Falta separar quantas dessas evidências são inventadas e quantas são cópias imperfeitas do trecho (espaços, hifenização, números por extenso); se forem as segundas, afrouxar a conferência é a próxima coisa a fazer, antes de treinar.
3. **Com harness, o tamanho do modelo importa.** Do nível 2 em diante, com a evidência conferida, o 14B acerta de 18 a 24 pontos a mais que o 4B, e nenhum intervalo cruza o zero. O harness não compensou o tamanho: o melhor 4B conferido (nível 4, 25,2%) fica abaixo do pior 14B conferido (nível 2, 36,6%).
4. **Autoconsistência e refinamento rendem pouco e custam caro.** No 14B, o nível 3 soma 6 pontos ao nível 2 e o nível 4 não soma nada ao 3. No 4B, os dois somam uns 9 pontos juntos. O 14B nos níveis 3 e 4 levou cerca de 1h50 por célula, contra uns 55 minutos nos níveis 0 e 1.
5. **Precisão estável em ~83% no 14B conferido.** Quando o 14B entrega uma alíquota com evidência conferida, ela bate com o gabarito em cerca de 5 de cada 6 pares, em todos os níveis de 2 a 4. Para o uso pretendido (alíquotas com fonte, revisáveis), esse é o número que mais importa, junto com a cobertura.

## Limites

- **Gabarito prata.** Ele vem do cadastro nacional, não da leitura da lei. Os 19 pares em DIVERGE foram conferidos na lei a partir da execução 8 (14B nível 2), o que pode favorecer um pouco essa configuração nesses pares.
- **Abstenção correta** ficou sem medida, pelo motivo acima.
- **Um extrato, uma semente.** Todas as células usam a mesma semente (42) e as mesmas fotografias; a variação entre rodadas não foi medida.
- **Tempos aproximados.** As durações vêm do início de cada execução e incluem pausas e retomadas; servem só como ordem de grandeza.

## Como reproduzir

```powershell
.venv\Scripts\agents-iss matriz
.venv\Scripts\agents-iss avaliar
.venv\Scripts\agents-iss avaliar --comparar 13 8
```

`avaliar` sem `--execucao` pega a execução completa mais nova de cada configuração. `--comparar A B` dá B − A nos mesmos pares.
