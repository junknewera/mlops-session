import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import onnx
import pandas as pd
import torch
from onnxruntime.quantization import QuantType, quantize_dynamic
from onnxruntime.quantization.shape_inference import quant_pre_process
from torch import nn
from torch.utils.data import DataLoader, TensorDataset

from scoring.runtime import FEATURES, TARGET, digest, matrix


class Linear(nn.Linear):
    def forward(self, x):
        # Явный MatMul упрощает квантование в ONNX.
        return x @ self.weight.T + self.bias


class Net(nn.Module):
    def __init__(self):
        super().__init__()
        self.register_buffer('mean', torch.zeros(len(FEATURES)))
        self.register_buffer('scale', torch.ones(len(FEATURES)))
        self.layers = nn.Sequential(Linear(len(FEATURES), 128), nn.ReLU(),
                                    Linear(128, 64), nn.ReLU(), Linear(64, 1))

    def forward(self, x):
        return self.layers((x - self.mean) / self.scale).squeeze(-1)


def load_torch(directory):
    model = Net()
    model.load_state_dict(torch.load(directory / 'weights.pt', weights_only=True))
    return model.eval()


def train(source, out, seed, epochs):
    torch.set_num_threads(1)
    torch.manual_seed(seed)
    data = pd.read_csv(source)
    x = torch.from_numpy(matrix(data))
    if set(data[TARGET].unique()) != {0, 1} or len(data) < 256:
        raise ValueError('training requires both binary labels and at least 256 rows')
    y = torch.tensor(data[TARGET].to_numpy(), dtype=torch.float32)
    net = Net()
    net.mean.copy_(x.mean(0))
    net.scale.copy_(x.std(0).clamp_(min=1e-6))
    batches = DataLoader(TensorDataset(x, y), batch_size=256, shuffle=True)
    optimizer = torch.optim.AdamW(net.parameters(), lr=0.001)
    for _ in range(epochs):
        for xb, yb in batches:
            optimizer.zero_grad()
            nn.functional.binary_cross_entropy_with_logits(net(xb), yb).backward()
            optimizer.step()
    out.mkdir(parents=True, exist_ok=True)
    torch.save(net.state_dict(), out / 'weights.pt')
    graph = out / 'model.onnx'
    torch.onnx.export(nn.Sequential(net.eval(), nn.Sigmoid()), x[:2], str(graph),
                      input_names=['features'], output_names=['probability'],
                      dynamic_axes={'features': {0: 'batch'}, 'probability': {0: 'batch'}},
                      opset_version=17, dynamo=False)
    onnx.checker.check_model(str(graph))
    with TemporaryDirectory() as tmp:
        prepared = Path(tmp) / 'prepared.onnx'
        quant_pre_process(str(graph), str(prepared), skip_optimization=True)
        quantize_dynamic(str(prepared), str(out / 'model-int8.onnx'),
                         weight_type=QuantType.QInt8, per_channel=True, op_types_to_quantize=['MatMul'])
    quantized = onnx.load(str(out / 'model-int8.onnx'))
    onnx.checker.check_model(quantized)
    if not any(node.op_type == 'MatMulInteger' for node in quantized.graph.node):
        raise RuntimeError('no quantized layers')
    files = {name: digest(out / name) for name in ('weights.pt', 'model.onnx', 'model-int8.onnx')}
    (out / 'metadata.json').write_text(json.dumps({
        'features': list(FEATURES), 'source_sha256': digest(source), 'seed': seed, 'epochs': epochs,
        'version': files['model-int8.onnx'][:16], 'files': files,
    }, indent=2) + '\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--train', type=Path, default=Path('data/processed/train.csv'))
    parser.add_argument('--out', type=Path, default=Path('models/scoring-a'))
    parser.add_argument('--seed', type=int, default=42)
    parser.add_argument('--epochs', type=int, default=24)
    args = parser.parse_args()
    train(args.train, args.out, args.seed, args.epochs)
