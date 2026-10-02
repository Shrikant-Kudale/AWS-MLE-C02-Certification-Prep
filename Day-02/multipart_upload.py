"""Parallel S3 multipart upload with abort-on-failure, stale-upload removal and cleanup."""
import argparse
import datetime as dt
import math
import os
from concurrent.futures import ThreadPoolExecutor, as_completed

import boto3
from botocore.config import Config

MIB = 1024 * 1024
MIN_PART = 5 * MIB
MAX_PART = 5 * 1024 * MIB
MAX_PARTS = 10_000


def choose_part_size(file_size, requested):
    """Return a part size that respects S3 limits for this file."""
    part_size = max(requested, MIN_PART, math.ceil(file_size / MAX_PARTS))
    if part_size > MAX_PART:
        raise ValueError("file is too large for S3 multipart limits")
    return part_size


def upload_part(s3, path, bucket, key, upload_id, number, offset, length):
    with open(path, "rb") as handle:
        handle.seek(offset)
        body = handle.read(length)
    response = s3.upload_part(
        Bucket=bucket, Key=key, UploadId=upload_id, PartNumber=number,
        Body=body, ChecksumAlgorithm="SHA256",
    )
    return {"PartNumber": number, "ETag": response["ETag"], "ChecksumSHA256": response["ChecksumSHA256"]}


def upload(s3, args):
    size = os.path.getsize(args.file)
    encryption = {}
    if args.kms_key_id:
        encryption = {"ServerSideEncryption": "aws:kms", "SSEKMSKeyId": args.kms_key_id,
                      "BucketKeyEnabled": True}
    if size < MIN_PART:
        with open(args.file, "rb") as handle:
            s3.put_object(Bucket=args.bucket, Key=args.key, Body=handle, **encryption)
        print(f"Uploaded {size} bytes with a single PutObject")
        return

    part_size = choose_part_size(size, args.part_size_mib * MIB)
    upload_id = s3.create_multipart_upload(
        Bucket=args.bucket, Key=args.key, ChecksumAlgorithm="SHA256", **encryption
    )["UploadId"]
    try:
        # Each worker holds one part in memory: workers * part size bounds memory use.
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            futures = [
                pool.submit(upload_part, s3, args.file, args.bucket, args.key, upload_id,
                            index + 1, offset, min(part_size, size - offset))
                for index, offset in enumerate(range(0, size, part_size))
            ]
            parts = []
            try:
                for future in as_completed(futures):
                    parts.append(future.result())
                    print(f"Part {parts[-1]['PartNumber']} done ({len(parts)}/{len(futures)})")
            except BaseException:
                for future in futures:
                    future.cancel()
                raise
        parts.sort(key=lambda part: part["PartNumber"])
        s3.complete_multipart_upload(
            Bucket=args.bucket, Key=args.key, UploadId=upload_id,
            MultipartUpload={"Parts": parts},
        )
    except BaseException:
        # Leaving the pool context waits for in-flight parts, so abort runs after them.
        s3.abort_multipart_upload(Bucket=args.bucket, Key=args.key, UploadId=upload_id)
        print("Upload failed or was interrupted; multipart upload aborted")
        raise
    print(f"Completed s3://{args.bucket}/{args.key}")


def abort_stale(s3, args):
    cutoff = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=args.older_than_hours)
    paginator = s3.get_paginator("list_multipart_uploads")
    count = 0
    for page in paginator.paginate(Bucket=args.bucket, Prefix=args.prefix):
        for item in page.get("Uploads", []):
            if item["Initiated"] <= cutoff:
                s3.abort_multipart_upload(Bucket=args.bucket, Key=item["Key"], UploadId=item["UploadId"])
                count += 1
                print(f"Aborted {item['Key']}")
    print(f"Aborted {count} stale uploads")


def cleanup(s3, args):
    if not args.prefix:
        raise SystemExit("refusing to delete with an empty prefix")
    paginator = s3.get_paginator("list_objects_v2")
    total = 0
    for page in paginator.paginate(Bucket=args.bucket, Prefix=args.prefix):
        keys = [{"Key": item["Key"]} for item in page.get("Contents", [])]
        if not keys:
            continue
        if args.yes:
            response = s3.delete_objects(Bucket=args.bucket, Delete={"Objects": keys, "Quiet": True})
            if response.get("Errors"):
                raise SystemExit(f"delete errors: {response['Errors']}")
        else:
            for item in keys:
                print(f"Would delete {item['Key']}")
        total += len(keys)
    print(f"{'Deleted' if args.yes else 'Dry run, matched'} {total} objects")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--region")
    commands = parser.add_subparsers(dest="command", required=True)

    up = commands.add_parser("upload")
    up.add_argument("--file", required=True)
    up.add_argument("--bucket", required=True)
    up.add_argument("--key", required=True)
    up.add_argument("--part-size-mib", type=int, default=64)
    up.add_argument("--workers", type=int, default=4)
    up.add_argument("--kms-key-id")
    up.set_defaults(handler=upload)

    stale = commands.add_parser("abort-stale")
    stale.add_argument("--bucket", required=True)
    stale.add_argument("--prefix", default="")
    stale.add_argument("--older-than-hours", type=int, default=24)
    stale.set_defaults(handler=abort_stale)

    clean = commands.add_parser("cleanup")
    clean.add_argument("--bucket", required=True)
    clean.add_argument("--prefix", required=True)
    clean.add_argument("--yes", action="store_true", help="actually delete; default is a dry run")
    clean.set_defaults(handler=cleanup)

    args = parser.parse_args()
    config = Config(retries={"max_attempts": 10, "mode": "adaptive"}, max_pool_connections=32)
    s3 = boto3.client("s3", region_name=args.region, config=config)
    args.handler(s3, args)


if __name__ == "__main__":
    main()
