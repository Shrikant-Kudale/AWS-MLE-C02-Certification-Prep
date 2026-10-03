"""Produce JSON events to an Amazon MSK topic using IAM authentication.

Requires kafka-python and aws-msk-iam-sasl-signer-python, network access to the
brokers (port 9098 for IAM inside the VPC), an existing topic, and kafka-cluster
IAM permissions (Connect, DescribeTopic, WriteData).
"""
import argparse
import datetime as dt
import json
import random
import uuid

from aws_msk_iam_sasl_signer import MSKAuthTokenProvider
from kafka import KafkaProducer

try:  # newer kafka-python releases
    from kafka.sasl.oauth import AbstractTokenProvider
except ImportError:  # older releases
    from kafka.oauth.abstract import AbstractTokenProvider


class TokenProvider(AbstractTokenProvider):
    def __init__(self, region):
        self.region = region

    def token(self):
        token, _expiry_ms = MSKAuthTokenProvider.generate_auth_token(self.region)
        return token


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bootstrap", required=True, help="comma-separated broker list")
    parser.add_argument("--topic", required=True)
    parser.add_argument("--region", required=True)
    parser.add_argument("--count", type=int, default=100)
    args = parser.parse_args()

    producer = KafkaProducer(
        bootstrap_servers=args.bootstrap.split(","),
        security_protocol="SASL_SSL",
        sasl_mechanism="OAUTHBEARER",
        sasl_oauth_token_provider=TokenProvider(args.region),
        key_serializer=lambda key: key.encode("utf-8"),
        value_serializer=lambda value: json.dumps(value).encode("utf-8"),
        acks="all",
        retries=5,
        # One in-flight request preserves per-partition order across retries.
        max_in_flight_requests_per_connection=1,
        linger_ms=50,
    )
    try:
        futures = []
        for _ in range(args.count):
            customer = f"c{random.randrange(1000):06d}"
            event = {
                "event_id": str(uuid.uuid4()),
                "customer_id": customer,
                "event_type": random.choice(["view", "cart", "purchase"]),
                "amount": round(random.uniform(1, 500), 2),
                "event_time": dt.datetime.now(dt.timezone.utc).isoformat(),
            }
            futures.append(producer.send(args.topic, key=customer, value=event))
        producer.flush(timeout=60)
        for future in futures:
            future.get(timeout=30)  # raises if delivery failed
        print(f"Delivered {len(futures)} records to {args.topic}")
    finally:
        producer.close()


if __name__ == "__main__":
    main()
